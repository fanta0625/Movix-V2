"""Process memory observation for the opt-in Preview memory ledger.

Windows keeps three different numbers that are easy to confuse, so this module
reports them separately and never adds them together:

* **Working Set** ("WS") = resident pages of the process, shared pages included.
  ``psutil`` exposes it as ``memory_info().rss``.  It can be large for reasons
  that have nothing to do with this application (DLLs, font caches).
* **Private Working Set** ("PWS") = resident pages that only this process owns.
  ``psutil`` exposes it as ``memory_full_info().uss`` on Windows, which is
  queried through ``QueryWorkingSetEx``.  This is the closest single number to
  "memory this application actually holds right now".
* **Private Bytes** ("PB", commit / ``PrivateUsage``) = private *committed*
  address space, resident or not.  ``psutil`` exposes it as
  ``memory_info().private``.  A page can stay committed but get trimmed to the
  standby list, so this number does not fall as fast as PWS when memory is
  released back to the allocator.

Nothing here is imported by ``src/``.  Sampling is best effort: a platform
without these counters reports ``available: false`` and the reason instead of
guessing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import subprocess
import threading
import time
from typing import Any

try:  # pragma: no cover - exercised only where psutil is installed
    import psutil
except ImportError:  # pragma: no cover - the tool reports the gap instead
    psutil = None


_DEFAULT_INTERVAL_S = 0.2
_TYPEPERF_TIMEOUT_S = 20

_METRICS = ("ws", "pws", "priv")


def _mb(value: int | float | None) -> float | None:
    if value is None:
        return None
    return round(float(value) / 1e6, 1)


@dataclass(frozen=True, slots=True)
class MemorySample:
    """One monotonic observation of this process and its children."""

    elapsed_s: float
    ws: int
    pws: int
    priv: int
    threads: int
    child_ws: int
    child_priv: int
    child_count: int

    def as_dict(self) -> dict[str, Any]:
        return {
            "elapsed_s": round(self.elapsed_s, 3),
            "ws_mb": _mb(self.ws),
            "pws_mb": _mb(self.pws),
            "priv_mb": _mb(self.priv),
            "threads": self.threads,
            "child_processes": self.child_count,
            "child_ws_mb": _mb(self.child_ws),
            "child_priv_mb": _mb(self.child_priv),
        }


@dataclass(slots=True)
class WindowStatistics:
    """Peak / steady / growth summary of one observation window."""

    samples: int = 0
    peak: dict[str, float] = field(default_factory=dict)
    first: dict[str, float] = field(default_factory=dict)
    steady: dict[str, float] = field(default_factory=dict)
    slope_mb_per_minute: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "samples": self.samples,
            "peak_mb": dict(self.peak),
            "first_mb": dict(self.first),
            "steady_mb": dict(self.steady),
            "slope_mb_per_minute": dict(self.slope_mb_per_minute),
        }


def _slope_points(points: list[tuple[float, float]]) -> float:
    """Least-squares slope of ``value`` against ``seconds``, per minute."""

    if len(points) < 3:
        return 0.0
    count = float(len(points))
    mean_x = sum(x for x, _ in points) / count
    mean_y = sum(y for _, y in points) / count
    numerator = sum((x - mean_x) * (y - mean_y) for x, y in points)
    denominator = sum((x - mean_x) ** 2 for x, _ in points)
    if denominator <= 0:
        return 0.0
    return round(numerator / denominator * 60.0, 1)


def summarize(samples: list[MemorySample]) -> WindowStatistics:
    """Summarize one bounded window using the same metric names everywhere."""

    statistics = WindowStatistics(samples=len(samples))
    if not samples:
        return statistics
    tail = samples[len(samples) // 2 :]
    for metric in _METRICS:
        values = [getattr(sample, metric) for sample in samples]
        statistics.peak[metric] = _mb(max(values))
        statistics.first[metric] = _mb(values[0])
        statistics.steady[metric] = _mb(sum(values[-5:]) / len(values[-5:]))
        statistics.slope_mb_per_minute[metric] = _slope_points(
            [
                (sample.elapsed_s, value / 1e6)
                for sample, value in zip(samples, values)
            ]
        )
        # A window whose peak is far above its own tail is a spike, not growth;
        # both are visible in the reported numbers.
        if tail:
            statistics.peak.setdefault(
                f"{metric}_tail_peak",
                _mb(max(getattr(sample, metric) for sample in tail)),
            )
    return statistics


class ProcessMemorySampler:
    """Sample this process (and its children) from a daemon thread."""

    def __init__(
        self,
        *,
        interval_s: float = _DEFAULT_INTERVAL_S,
        enabled: bool = True,
    ) -> None:
        if isinstance(interval_s, bool) or not isinstance(interval_s, (int, float)):
            raise TypeError("interval_s must be a number")
        if interval_s <= 0:
            raise ValueError("interval_s must be positive")
        self._interval_s = float(interval_s)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._process: Any = None
        self._started_monotonic = 0.0
        self._samples: list[MemorySample] = []
        self._sample_failures = 0
        self._available = enabled and psutil is not None
        self._reason = (
            "disabled by --no-memory-sampling"
            if not enabled
            else "" if psutil is not None else "psutil is not installed"
        )

    @property
    def available(self) -> bool:
        return self._available

    @property
    def reason(self) -> str:
        return self._reason

    @property
    def samples(self) -> list[MemorySample]:
        return list(self._samples)

    def start(self) -> None:
        if not self._available or self._thread is not None:
            return
        self._process = psutil.Process(os.getpid())
        self._started_monotonic = time.monotonic()
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._run,
            name="movix-preview-memory-sampler",
            daemon=True,
        )
        self._thread.start()

    def _run(self) -> None:
        process = self._process
        while not self._stop.wait(self._interval_s):
            try:
                self._samples.append(self._observe(process))
            except Exception as error:  # pragma: no cover - lost access
                self._reason = f"sampling stopped: {type(error).__name__}"
                return

    def _observe(self, process: Any) -> MemorySample:
        info = process.memory_info()
        full = process.memory_full_info()
        children = process.children(recursive=True)
        child_ws = 0
        child_priv = 0
        live_children = 0
        for child in children:
            try:
                child_info = child.memory_info()
            except Exception:
                continue
            live_children += 1
            child_ws += child_info.rss
            child_priv += child_info.private
        return MemorySample(
            elapsed_s=time.monotonic() - self._started_monotonic,
            ws=info.rss,
            pws=getattr(full, "uss", info.rss),
            priv=info.private,
            threads=process.num_threads(),
            child_ws=child_ws,
            child_priv=child_priv,
            child_count=live_children,
        )

    def stop(self) -> None:
        thread = self._thread
        if thread is not None:
            self._stop.set()
            thread.join(timeout=2.0)
        self._thread = None

    def observe_now(self) -> MemorySample | None:
        if self._process is None or not self._available:
            return None
        try:
            return self._observe(self._process)
        except Exception:
            self._sample_failures += 1
            return None

    def window(self, start_index: int) -> WindowStatistics:
        return summarize(self._samples[start_index:])

    def as_dict(self) -> dict[str, Any]:
        return {
            "available": self._available,
            "reason": self._reason,
            "interval_s": self._interval_s,
            "samples": len(self._samples),
            "failed_observations": self._sample_failures,
        }


def gpu_process_memory(pid: int | None = None) -> dict[str, Any]:
    """One PDH ``GPU Process Memory`` query for this PID, or a neutral gap.

    GPU dedicated/shared memory is not process memory and must never be added
    to Working Set or Private Bytes.  ``typeperf`` is queried once per call;
    a missing tool, a permission failure or no matching instance is reported
    as an explicit gap instead of an inferred value.
    """

    resolved = os.getpid() if pid is None else pid
    counters = [
        r"\GPU Process Memory(pid_*_*)\Dedicated Usage",
        r"\GPU Process Memory(pid_*_*)\Shared Usage",
    ]
    try:
        completed = subprocess.run(
            ["typeperf", "-sc", "1", *counters],
            capture_output=True,
            text=True,
            timeout=_TYPEPERF_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as error:
        return {
            "measured": False,
            "reason": f"typeperf unavailable: {type(error).__name__}",
            "pid": resolved,
        }
    if completed.returncode != 0:
        return {
            "measured": False,
            "reason": f"typeperf exit {completed.returncode}",
            "pid": resolved,
        }
    dedicated = 0
    shared = 0
    matched = False
    for line in completed.stdout.splitlines():
        if f"pid_{resolved}_" not in line:
            continue
        matched = True
        parts = [part.strip().strip('"') for part in line.split(",")]
        values = []
        for part in parts[1:]:
            try:
                values.append(float(part))
            except ValueError:
                values.append(None)
        if "dedicated usage" in line.lower() and values:
            dedicated += int(values[0] or 0)
        elif "shared usage" in line.lower() and values:
            shared += int(values[0] or 0)
    return {
        "measured": matched,
        "reason": "" if matched else "no GPU process memory instance for this PID",
        "pid": resolved,
        "dedicated_mb": _mb(dedicated) if matched else None,
        "shared_mb": _mb(shared) if matched else None,
        "metric_note": (
            "GPU dedicated/shared memory is reported separately and is not "
            "part of Working Set or Private Bytes"
        ),
    }


def exited_process_report(pid: int) -> dict[str, Any]:
    """Confirm a process is gone and no child of it survived."""

    if psutil is None:
        return {"available": False, "reason": "psutil is not installed"}
    running = psutil.pid_exists(pid)
    residue: list[str] = []
    if running:
        try:
            process = psutil.Process(pid)
            residue = [
                f"{child.pid}:{_safe_name(child)}"
                for child in process.children(recursive=True)
            ]
        except Exception:
            residue = []
    return {
        "available": True,
        "pid": pid,
        "process_alive": running,
        "child_residue": residue,
    }


def _safe_name(process: Any) -> str:
    try:
        return str(process.name())
    except Exception:
        return "unknown"


__all__ = [
    "MemorySample",
    "ProcessMemorySampler",
    "WindowStatistics",
    "exited_process_report",
    "gpu_process_memory",
    "summarize",
]
