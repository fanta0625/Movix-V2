"""Bounded, opt-in performance observation for the Preview playback chain.

This module owns only analysis state: capacities, counters, per-request
latency records and percentile summaries. It imports no Qt, PyAV or product
module, so the sampling/capacity/lifecycle rules can be verified without a
media backend. The observation is passive: it never drives or schedules
playback, and ``close()`` drops every reference it holds.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final


_DEFAULT_MAX_SAMPLES: Final = 50_000
_DEFAULT_MAX_REQUESTS: Final = 20_000


def percentile(values: list[float], fraction: float) -> float | None:
    """Linear-interpolated percentile; ``None`` for an empty sample."""

    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def summarize_durations_ns(values: list[int]) -> dict[str, float | int | None]:
    """Summarize nanosecond durations into millisecond percentiles."""

    milliseconds = [value / 1_000_000 for value in values]
    return {
        "samples": len(milliseconds),
        "p50_ms": percentile(milliseconds, 0.50),
        "p95_ms": percentile(milliseconds, 0.95),
        "max_ms": max(milliseconds) if milliseconds else None,
    }


@dataclass(slots=True)
class _RequestRecord:
    """Per-request phase timestamps and terminal classification."""

    submit_ns: int
    worker_start_ns: int | None = None
    decode_done_ns: int | None = None
    accept_ns: int | None = None
    panel_ns: int | None = None
    superseded_at_submit: bool = False
    outcome: str = "pending"


class PreviewObservation:
    """One bounded sampling session over the production Preview chain.

    Every ``record_*`` call is a no-op once :meth:`close` runs, so a late
    worker callback cannot resurrect state after the sampling window ends.
    """

    def __init__(
        self,
        *,
        max_stage_samples: int = _DEFAULT_MAX_SAMPLES,
        max_requests: int = _DEFAULT_MAX_REQUESTS,
    ) -> None:
        for name, value in (
            ("max_stage_samples", max_stage_samples),
            ("max_requests", max_requests),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"{name} must be a positive integer")
        self._max_stage_samples = max_stage_samples
        self._max_requests = max_requests
        self._closed = False
        self._truncated = False
        self._stage_ns: dict[str, list[int]] = {}
        self._stream_ns: dict[str, list[int]] = {}
        self._peaks: dict[str, float] = {}
        self._counters: dict[str, int] = {}
        self._notes: dict[str, object] = {}
        self._requests: dict[int, _RequestRecord] = {}
        self._request_key_to_serial: dict[tuple, int] = {}

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def truncated(self) -> bool:
        return self._truncated

    @property
    def request_count(self) -> int:
        return len(self._requests)

    def record_stage(self, stage: str, duration_ns: int) -> None:
        """Append one duration sample measured at a production owner boundary."""

        if self._closed or not isinstance(stage, str) or not stage:
            return
        if (
            isinstance(duration_ns, bool)
            or not isinstance(duration_ns, int)
            or duration_ns < 0
        ):
            return
        samples = self._stage_ns.setdefault(stage, [])
        if len(samples) >= self._max_stage_samples:
            self._truncated = True
            return
        samples.append(duration_ns)

    def increment(self, counter: str, amount: int = 1) -> None:
        if self._closed or not isinstance(counter, str) or not counter:
            return
        if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
            return
        self._counters[counter] = self._counters.get(counter, 0) + amount

    def record_timestamp(self, stream: str, timestamp_ns: int) -> None:
        """Append one event timestamp for cadence/interval analysis.

        Timestamps share the stage capacity bound; ``close()`` drops them.
        """

        if self._closed or not isinstance(stream, str) or not stream:
            return
        if (
            isinstance(timestamp_ns, bool)
            or not isinstance(timestamp_ns, int)
            or timestamp_ns < 0
        ):
            return
        samples = self._stream_ns.setdefault(stream, [])
        if len(samples) >= self._max_stage_samples:
            self._truncated = True
            return
        samples.append(timestamp_ns)

    def observe_peak(self, name: str, value: float | int) -> None:
        """Track the maximum of one scalar observation (CPU/RSS/threads)."""

        if self._closed or not isinstance(name, str) or not name:
            return
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return
        current = self._peaks.get(name)
        if current is None or value > current:
            self._peaks[name] = float(value)

    def note(self, key: str, value: object) -> None:
        if self._closed or not isinstance(key, str) or not key:
            return
        self._notes[key] = value

    def submit(
        self,
        serial: int,
        timestamp_ns: int,
        *,
        superseded_at_submit: bool = False,
    ) -> None:
        """Record one video request submission on the owner's request slot."""

        if self._closed:
            return
        if serial in self._requests:
            return
        if len(self._requests) >= self._max_requests:
            self._truncated = True
            return
        self._requests[serial] = _RequestRecord(
            submit_ns=timestamp_ns,
            superseded_at_submit=superseded_at_submit,
        )

    def worker_start(self, serial: int, timestamp_ns: int) -> None:
        record = self._request(serial)
        if record is not None and record.worker_start_ns is None:
            record.worker_start_ns = timestamp_ns

    def decode_done(self, serial: int, timestamp_ns: int) -> None:
        record = self._request(serial)
        if record is not None and record.decode_done_ns is None:
            record.decode_done_ns = timestamp_ns

    def register_request_key(self, serial: int, request_key: tuple) -> None:
        """Bind one submitted serial to its request identity for panel lookup."""

        if self._closed:
            return
        if serial in self._requests:
            self._request_key_to_serial[request_key] = serial

    def accept(self, serial: int, timestamp_ns: int) -> None:
        """Record the adapter's accept decision for one serial."""

        record = self._request(serial)
        if record is not None and record.accept_ns is None:
            record.accept_ns = timestamp_ns

    def panel_update(self, request_key: tuple, timestamp_ns: int) -> None:
        serial = self._request_key_to_serial.get(request_key)
        if serial is None:
            return
        record = self._request(serial)
        if record is not None and record.panel_ns is None:
            record.panel_ns = timestamp_ns

    def outcome(self, serial: int, outcome: str) -> None:
        """Tag a terminal classification: replaced/stale/cancelled/failed."""

        record = self._request(serial)
        if record is not None and record.outcome == "pending":
            record.outcome = outcome

    def _request(self, serial: int) -> _RequestRecord | None:
        if self._closed:
            return None
        return self._requests.get(serial)

    def stage_summary(self) -> dict[str, dict]:
        return {
            stage: summarize_durations_ns(samples)
            for stage, samples in sorted(self._stage_ns.items())
        }

    def stream_intervals(self, stream: str) -> dict[str, float | int | None]:
        """Summarize the gaps between consecutive timestamps of one stream.

        This is the application-level cadence proxy: it is measured between
        owner callbacks and label repaints, never between physical vblanks.
        """

        samples = self._stream_ns.get(stream, [])
        if len(samples) < 2:
            return {
                "count": len(samples),
                "samples": 0,
                "span_ms": None,
                "p50_ms": None,
                "p95_ms": None,
                "max_ms": None,
                "gaps_over_2x_p50": 0,
            }
        ordered = sorted(samples)
        diffs = [end - start for start, end in zip(ordered, ordered[1:])]
        summary = summarize_durations_ns(diffs)
        p50 = summary["p50_ms"]
        summary["gaps_over_2x_p50"] = (
            0
            if not p50
            else sum(1 for gap in diffs if gap / 1_000_000 > 2 * p50)
        )
        summary["count"] = len(ordered)
        summary["span_ms"] = (ordered[-1] - ordered[0]) / 1_000_000
        return summary

    def stream_summary(self) -> dict[str, dict]:
        return {
            stream: self.stream_intervals(stream)
            for stream in sorted(self._stream_ns)
        }

    def peaks(self) -> dict[str, float]:
        return dict(self._peaks)

    def latency_summary(self) -> dict[str, dict]:
        pairs = {
            "submit_to_worker_start": ("submit_ns", "worker_start_ns"),
            "worker_start_to_decode_done": ("worker_start_ns", "decode_done_ns"),
            "decode_done_to_accept": ("decode_done_ns", "accept_ns"),
            "accept_to_panel": ("accept_ns", "panel_ns"),
            "submit_to_accept": ("submit_ns", "accept_ns"),
            "submit_to_panel": ("submit_ns", "panel_ns"),
        }
        summary: dict[str, dict] = {}
        for name, (start, end) in pairs.items():
            values = [
                getattr(record, end) - getattr(record, start)
                for record in self._requests.values()
                if getattr(record, start) is not None
                and getattr(record, end) is not None
            ]
            summary[name] = summarize_durations_ns(values)
        return summary

    def counters(self) -> dict[str, int]:
        result = dict(self._counters)
        outcomes: dict[str, int] = {}
        for record in self._requests.values():
            if record.outcome != "pending":
                outcomes[record.outcome] = outcomes.get(record.outcome, 0) + 1
        result["requests_total"] = len(self._requests)
        result["requests_superseded_at_submit"] = sum(
            1 for record in self._requests.values() if record.superseded_at_submit
        )
        result["requests_accepted"] = sum(
            1 for record in self._requests.values() if record.accept_ns is not None
        )
        for outcome, count in sorted(outcomes.items()):
            result[f"requests_{outcome}"] = count
        return result

    def summary(self) -> dict:
        return {
            "closed": self._closed,
            "truncated": self._truncated,
            "max_stage_samples": self._max_stage_samples,
            "max_requests": self._max_requests,
            "counters": self.counters(),
            "notes": dict(self._notes),
            "stages": self.stage_summary(),
            "streams": self.stream_summary(),
            "peaks": self.peaks(),
            "latencies": self.latency_summary(),
        }

    def close(self) -> None:
        """Drop every sample and reference; further recording is ignored."""

        if self._closed:
            return
        self._closed = True
        self._stage_ns.clear()
        self._stream_ns.clear()
        self._peaks.clear()
        self._counters.clear()
        self._notes.clear()
        self._requests.clear()
        self._request_key_to_serial.clear()


__all__ = [
    "PreviewObservation",
    "percentile",
    "summarize_durations_ns",
]
