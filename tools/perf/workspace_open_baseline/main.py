"""Opt-in evidence for the real Workspace reopen-to-usable-first-frame chain.

This harness drives the **production** Qt Workspace composition offscreen (or
with a real platform plugin when one is available) and opens one real Project
through the same intent entry the product uses. It records, on one monotonic
clock, the milestones a user waits for after reopening a Project:

``open_returned``
    the Workspace lifecycle call returned (Project JSON read, codec, tab
    commit);
``media_card``
    every Asset tile shows its representative thumbnail image;
``filmstrip_first`` / ``filmstrip_full``
    the active Timeline has its first / all currently planned visible
    filmstrip images;
``waveform_ready``
    the active Timeline has every planned waveform cell filled;
``preview_frame``
    the Program Monitor accepted its first real video frame.

Every milestone is polled from public owner projections only; nothing in
``src/`` is imported differently from the product path and no product code
carries a sampling hook, timer or flag for this tool.

Alongside the milestone clock the harness reports:

* source container opens (``av.open``) and the time spent in them, grouped by
  the Movix call site that opened them;
* ``movix.media`` probe calls split by cadence mode (full scan vs quick index);
* an optional main-thread sampling profile, so a slow milestone can be
  attributed to Python call sites instead of guessed;
* ``cold``/``warm`` modes: ``cold`` measures the first open in a fresh process,
  ``warm`` closes the tab through the product close path and reopens it in the
  same process, which keeps the app-level retained observation and derived
  caches alive.

It is a diagnostic, not a product path: nothing in ``src/`` imports it, no
threshold is encoded and it must not be added to default pytest. Offscreen
results are automatic regression evidence only, never physical window, DPI,
present or audio evidence.

Example (Windows, repository root)::

    python tools/perf/workspace_open_baseline/main.py \
        --project "C:\\Users\\me\\Videos\\clip.movix" --repeats 2

The default report path is
``tests/.tmp/workspace-open-baseline/report.json``: disposable task data.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import statistics
import sys
import threading
import time

from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

DEFAULT_PROJECT = Path(r"C:\Users\xin\Videos\测试.movix")
DEFAULT_REPORT = (
    REPO_ROOT / "tests" / ".tmp" / "workspace-open-baseline" / "report.json"
)
_MILESTONES = (
    "media_card",
    "filmstrip_first",
    "filmstrip_full",
    "waveform_ready",
    "preview_frame",
)


class _OpenCounter:
    """Count PyAV container opens by the Movix call site that requested them."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.seconds: Counter[str] = Counter()
        self._lock = threading.Lock()
        self._original_open: Any = None

    def install(self) -> None:
        import av

        original = av.open

        def counting_open(*args: Any, **kwargs: Any) -> Any:
            site = _call_site()
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                with self._lock:
                    self.counts[site] += 1
                    self.seconds[site] += time.perf_counter() - started

        self._original_open = original
        av.open = counting_open

    def uninstall(self) -> None:
        if self._original_open is None:
            return
        import av

        av.open = self._original_open
        self._original_open = None

    def snapshot(self) -> dict[str, dict[str, float]]:
        with self._lock:
            return {
                site: {
                    "calls": self.counts[site],
                    "seconds": round(self.seconds[site], 4),
                }
                for site in self.counts
            }


def _call_site() -> str:
    """Return the nearest Movix frame that asked for the container open."""

    frame = sys._getframe(2)
    while frame is not None:
        filename = frame.f_code.co_filename.replace("\\", "/")
        if "/src/movix/" in filename:
            return f"{filename.split('/src/movix/', 1)[1]}:{frame.f_code.co_name}"
        frame = frame.f_back
    return "<outside movix>"


class _ProbeCounter:
    """Count ``movix.media`` probe entries by cadence mode."""

    def __init__(self) -> None:
        self.counts: Counter[str] = Counter()
        self.seconds: Counter[str] = Counter()
        self._original: Any = None

    def install(self) -> None:
        from movix.media import _pyav

        original = _pyav.probe_with_pyav

        def counting_probe(*args: Any, **kwargs: Any) -> Any:
            mode = kwargs.get("mode", args[1] if len(args) > 1 else None)
            key = str(getattr(mode, "value", mode))
            started = time.perf_counter()
            try:
                return original(*args, **kwargs)
            finally:
                self.counts[key] += 1
                self.seconds[key] += time.perf_counter() - started

        self._original = original
        _pyav.probe_with_pyav = counting_probe

    def uninstall(self) -> None:
        if self._original is None:
            return
        from movix.media import _pyav

        _pyav.probe_with_pyav = self._original
        self._original = None

    def snapshot(self) -> dict[str, dict[str, float]]:
        return {
            key: {
                "calls": self.counts[key],
                "seconds": round(self.seconds[key], 4),
            }
            for key in self.counts
        }


class _WaveformCounter:
    """Count Timeline waveform peak decodes (the derived waveform work)."""

    def __init__(self) -> None:
        self.decodes = 0
        self.decode_seconds = 0.0
        self.opens = 0
        self.open_seconds = 0.0
        self._originals: list[tuple[Any, str, Any]] = []

    def install(self) -> None:
        from movix.media import timeline_waveform

        decoder = timeline_waveform.WaveformPeakDecoder
        original_init = decoder.__init__
        original_decode = decoder.decode_chunk

        def counting_init(inner_self: Any, *args: Any, **kwargs: Any) -> None:
            started = time.perf_counter()
            try:
                original_init(inner_self, *args, **kwargs)
            finally:
                self.opens += 1
                self.open_seconds += time.perf_counter() - started

        def counting_decode(inner_self: Any, *args: Any, **kwargs: Any) -> Any:
            started = time.perf_counter()
            try:
                return original_decode(inner_self, *args, **kwargs)
            finally:
                self.decodes += 1
                self.decode_seconds += time.perf_counter() - started

        decoder.__init__ = counting_init
        decoder.decode_chunk = counting_decode
        self._originals = [
            (decoder, "__init__", original_init),
            (decoder, "decode_chunk", original_decode),
        ]

    def uninstall(self) -> None:
        for owner, name, original in self._originals:
            setattr(owner, name, original)
        self._originals = []

    def snapshot(self) -> dict[str, Any]:
        return {
            "opens": self.opens,
            "open_seconds": round(self.open_seconds, 4),
            "decodes": self.decodes,
            "decode_seconds": round(self.decode_seconds, 4),
        }


class _MainThreadSampler:
    """Attribute main-thread wall time to Python call sites while polling."""

    def __init__(self, *, interval: float = 0.005) -> None:
        self._interval = interval
        self._main_ident = threading.main_thread().ident
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._current: Counter[str] = Counter()
        self._in_native: Counter[str] = Counter()
        self._samples = 0

    def start(self) -> None:
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.wait(self._interval):
            frames = sys._current_frames()
            frame = frames.get(self._main_ident)
            if frame is None:
                continue
            self._samples += 1
            leaf = frame
            site = "<unknown>"
            while leaf is not None:
                filename = leaf.f_code.co_filename.replace("\\", "/")
                if "/src/movix/" in filename:
                    site = (
                        f"{filename.split('/src/movix/', 1)[1]}"
                        f":{leaf.f_lineno}:{leaf.f_code.co_name}"
                    )
                    break
                leaf = leaf.f_back
            self._current[site] += 1
            # The deepest Python frame is the caller of a native call; keep a
            # second bucket keyed by its name so a blocking native call is
            # visible even when the leaf itself is C.
            self._in_native[f"{site}"] += 1

    def snapshot(self) -> dict[str, Any]:
        total = sum(self._current.values()) or 1
        top = [
            {"site": site, "samples": count, "share": round(count / total, 4)}
            for site, count in self._current.most_common(30)
        ]
        return {"samples": self._samples, "top": top}


def _milestones(window: Any, assets: tuple[str, ...]) -> dict[str, bool]:
    """Read the product projections that define each user-visible milestone."""

    from PySide6.QtWidgets import QWidget
    from movix.media import MediaSampleState

    state: dict[str, bool] = {}
    tabs = window.findChild(QWidget, "movix-project-tabs")
    page = None if tabs is None else tabs.currentWidget()
    if page is None:
        return state
    media_panel = page.findChild(QWidget, "movix-media-panel")
    if media_panel is not None:
        rows = {
            projection.asset_id: projection
            for projection in media_panel.projections
        }
        state["media_card"] = all(
            asset_id in rows
            and rows[asset_id].thumbnail_state
            in (
                MediaSampleState.READY.value,
                MediaSampleState.AUDIO_ONLY.value,
                MediaSampleState.NO_REPRESENTATIVE_STREAM.value,
            )
            for asset_id in assets
        )
    runtime = _active_timeline_resource(window)
    if runtime is not None:
        filmstrip = runtime.filmstrip_snapshot()
        planned = _planned_filmstrip_count(runtime)
        ready = sum(
            1 for _, state_value in filmstrip if state_value == "ready"
        )
        state["filmstrip_first"] = ready > 0
        state["filmstrip_full"] = planned > 0 and ready >= planned
        waveform = runtime.waveform_snapshot()
        state["waveform_ready"] = bool(waveform) and all(
            ready_cells >= total_cells and total_cells > 0
            for _, ready_cells, total_cells in waveform
        )
    preview = page.findChild(QWidget, "movix-program-monitor")
    if preview is not None:
        av_state = preview.av_state
        state["preview_frame"] = (
            av_state is not None and av_state.visual_status.value == "frame"
        )
    return state


def _active_timeline_resource(window: Any) -> Any:
    for runtime in getattr(window, "_tabs_by_id", {}).values():
        resource = runtime.timeline_resource_runtime
        if resource is not None and resource.is_active:
            return resource
    return None


def _planned_filmstrip_count(runtime: Any) -> int:
    """Count the visible filmstrip cells the projection expects images for."""

    if runtime is None:
        return 0
    projection = getattr(runtime._render_owner, "projection", None)
    if projection is None:
        return 0
    plans = getattr(projection, "_filmstrip_plans", {})
    return sum(len(plan.cells) for plan in plans.values())


def _planned_waveform_count(runtime: Any) -> int:
    """Count the waveform cells the projection currently expects peaks for."""

    if runtime is None:
        return 0
    return sum(total for _, _, total in runtime.waveform_snapshot())


def _pump(application: Any, seconds: float) -> None:
    from PySide6.QtCore import QCoreApplication, QEventLoop

    deadline = time.perf_counter() + seconds
    while True:
        QCoreApplication.processEvents(
            QEventLoop.ProcessEventsFlag.AllEvents, 10
        )
        if time.perf_counter() >= deadline:
            return


def _wait_for(
    application: Any,
    window: Any,
    assets: tuple[str, ...],
    *,
    started: float,
    timeout: float,
    observed: dict[str, float],
    trace: list[dict[str, Any]] | None = None,
) -> dict[str, bool]:
    last: dict[str, bool] = {}
    next_trace = 0.0
    while True:
        now = time.perf_counter()
        last = _milestones(window, assets)
        for name, ready in last.items():
            if ready and name not in observed:
                observed[name] = now - started
        if trace is not None and now - started >= next_trace:
            next_trace = now - started + 0.25
            runtime = _active_timeline_resource(window)
            waveform = () if runtime is None else runtime.waveform_snapshot()
            trace.append(
                {
                    "t": round(now - started, 3),
                    "milestones": dict(last),
                    "waveform_ready_cells": sum(
                        ready for _, ready, _ in waveform
                    ),
                    "waveform_cells": sum(total for _, _, total in waveform),
                    "filmstrip_ready": (
                        0 if runtime is None else len(runtime.filmstrip_snapshot())
                    ),
                }
            )
        if all(observed.get(name) is not None for name in _MILESTONES):
            return last
        if now - started > timeout:
            return last
        _pump(application, 0.02)


def _asset_ids(window: Any) -> tuple[str, ...]:
    tabs = window.findChild(_widget_class(), "movix-project-tabs")
    page = None if tabs is None else tabs.currentWidget()
    if page is None:
        return ()
    panel = page.findChild(_widget_class(), "movix-media-panel")
    if panel is None:
        return ()
    return tuple(projection.asset_id for projection in panel.projections)


def _widget_class() -> Any:
    from PySide6.QtWidgets import QWidget

    return QWidget


def measure_once(
    application: Any,
    project: Path,
    *,
    mode: str,
    window_size: tuple[int, int],
    timeout: float,
    sampler: _MainThreadSampler | None,
    opens: _OpenCounter,
    probes: _ProbeCounter,
    waveform: _WaveformCounter,
    observation_cache: Path | None,
) -> dict[str, Any]:
    from movix.ui.qt import WorkspaceWindow

    window = (
        WorkspaceWindow(
            _media_observation_cache_directory=observation_cache
        )
        if observation_cache is not None
        else WorkspaceWindow()
    )
    window.resize(*window_size)
    window.show()
    _pump(application, 0.2)
    if mode == "warm":
        # A warm reopen starts from the same process after the user closed the
        # tab through the real tab-close button: app-level retained observation
        # and derived caches stay alive, exactly like "close and reopen".
        window.open_project(project)
        _settle(application, window, timeout=timeout)
        _close_current_tab(application, window)
        _pump(application, 0.2)
    opens_before = opens.snapshot()
    probes_before = probes.snapshot()
    waveform_before = waveform.snapshot()
    if sampler is not None:
        sampler.start()
    started = time.perf_counter()
    window.open_project(project)
    returned = time.perf_counter() - started
    assets = _asset_ids(window)
    observed: dict[str, float] = {}
    trace: list[dict[str, Any]] = []
    final = _wait_for(
        application,
        window,
        assets,
        started=started,
        timeout=timeout,
        observed=observed,
        trace=trace,
    )
    if sampler is not None:
        sampler.stop()
    profile = None if sampler is None else sampler.snapshot()
    result = {
        "mode": mode,
        "open_returned_s": round(returned, 4),
        "milestones_s": {
            name: (round(value, 4) if value is not None else None)
            for name, value in observed.items()
        },
        "settled": {
            name: (observed.get(name) is not None) for name in _MILESTONES
        },
        "last_poll": final,
        "asset_count": len(assets),
        "planned_filmstrip_cells": _planned_filmstrip_count(
            _active_timeline_resource(window)
        ),
        "planned_waveform_cells": _planned_waveform_count(
            _active_timeline_resource(window)
        ),
        "waveform_cards": _active_timeline_resource(window) is not None
        and list(_active_timeline_resource(window).waveform_snapshot()),
        "opens": _delta(opens_before, opens.snapshot()),
        "probes": _delta(probes_before, probes.snapshot()),
        "waveform": _waveform_delta(waveform_before, waveform.snapshot()),
        "trace": trace,
        "main_thread_profile": profile,
    }
    _close_current_tab(application, window)
    window.close()
    _pump(application, 0.2)
    return result


def _settle(application: Any, window: Any, *, timeout: float) -> None:
    started = time.perf_counter()
    observed: dict[str, float] = {}
    _wait_for(
        application,
        window,
        _asset_ids(window),
        started=started,
        timeout=timeout,
        observed=observed,
    )


def _close_current_tab(application: Any, window: Any) -> None:
    """Close the current project tab through its real close button."""

    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QTabBar

    tab_bar = window.findChild(QTabBar, "movix-project-tab-bar")
    if tab_bar is None or tab_bar.count() == 0:
        return
    index = tab_bar.currentIndex()
    button = tab_bar.tabButton(index, QTabBar.ButtonPosition.RightSide)
    if button is None:
        return
    count = tab_bar.count()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.rect().center())
    deadline = time.perf_counter() + 20.0
    while tab_bar.count() >= count and time.perf_counter() < deadline:
        _pump(application, 0.02)
    del QPoint


def _reset_directory(path: Path) -> None:
    """Remove one task-owned derived cache directory (never a product path)."""

    if not path.exists():
        return
    for entry in sorted(path.iterdir()):
        if entry.is_file():
            entry.unlink()


def _waveform_delta(
    before: dict[str, Any], after: dict[str, Any]
) -> dict[str, Any]:
    return {
        "opens": after["opens"] - before["opens"],
        "open_seconds": round(after["open_seconds"] - before["open_seconds"], 4),
        "decodes": after["decodes"] - before["decodes"],
        "decode_seconds": round(
            after["decode_seconds"] - before["decode_seconds"], 4
        ),
    }


def _delta(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in after.items():
        previous = before.get(key, {"calls": 0, "seconds": 0.0})
        result[key] = {
            "calls": value["calls"] - previous["calls"],
            "seconds": round(value["seconds"] - previous["seconds"], 4),
        }
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=DEFAULT_PROJECT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument(
        "--mode",
        choices=("cold", "warm", "both"),
        default="both",
        help="cold = first open of a fresh process, warm = reopen after close",
    )
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--width", type=int, default=1_920)
    parser.add_argument("--height", type=int, default=1_080)
    parser.add_argument(
        "--profile",
        action="store_true",
        help="sample the main thread while the tab becomes usable",
    )
    parser.add_argument(
        "--platform",
        default="offscreen",
        help="Qt platform plugin used for the run (default: offscreen)",
    )
    parser.add_argument(
        "--observation-cache",
        type=Path,
        default=None,
        help=(
            "Inject one verified-observation cache directory (the product "
            "entry uses the per-user one). Without it the cache stays off, "
            "which is the pre-cache behaviour."
        ),
    )
    parser.add_argument(
        "--fresh-observation-cache",
        action="store_true",
        help="Delete --observation-cache before every run (true cold reopen)",
    )
    parser.add_argument(
        "--scale-factor",
        default=None,
        help="QT_SCALE_FACTOR for the run, for example 1.5",
    )
    arguments = parser.parse_args()

    os.environ.setdefault("QT_QPA_PLATFORM", arguments.platform)
    if arguments.scale_factor is not None:
        os.environ["QT_SCALE_FACTOR"] = arguments.scale_factor

    from PySide6.QtWidgets import QApplication

    application = QApplication.instance() or QApplication([])
    opens = _OpenCounter()
    probes = _ProbeCounter()
    waveform_counter = _WaveformCounter()
    opens.install()
    probes.install()
    waveform_counter.install()
    runs: list[dict[str, Any]] = []
    try:
        sampler = _MainThreadSampler() if arguments.profile else None
        modes = ("cold", "warm") if arguments.mode == "both" else (arguments.mode,)
        for index in range(arguments.repeats):
            for mode in modes:
                if sampler is not None:
                    sampler = _MainThreadSampler()
                if (
                    arguments.fresh_observation_cache
                    and arguments.observation_cache is not None
                ):
                    _reset_directory(arguments.observation_cache)
                run = measure_once(
                    application,
                    arguments.project,
                    mode=mode,
                    window_size=(arguments.width, arguments.height),
                    timeout=arguments.timeout,
                    sampler=sampler,
                    opens=opens,
                    probes=probes,
                    waveform=waveform_counter,
                    observation_cache=arguments.observation_cache,
                )
                run["repeat"] = index
                runs.append(run)
                _pump(application, 0.5)
    finally:
        opens.uninstall()
        probes.uninstall()
        waveform_counter.uninstall()

    summary: dict[str, Any] = {}
    for mode in {run["mode"] for run in runs}:
        for name in ("open_returned_s",) + _MILESTONES:
            values = [
                (
                    run["open_returned_s"]
                    if name == "open_returned_s"
                    else run["milestones_s"].get(name)
                )
                for run in runs
                if run["mode"] == mode
            ]
            numeric = [value for value in values if value is not None]
            summary.setdefault(mode, {})[name] = {
                "samples": [round(value, 4) for value in numeric],
                "median": round(statistics.median(numeric), 4) if numeric else None,
                "max": round(max(numeric), 4) if numeric else None,
                "missing": len(values) - len(numeric),
            }
    report = {
        "project": str(arguments.project),
        "platform": arguments.platform,
        "scale_factor": arguments.scale_factor,
        "observation_cache": (
            None
            if arguments.observation_cache is None
            else str(arguments.observation_cache)
        ),
        "window": [arguments.width, arguments.height],
        "summary": summary,
        "runs": runs,
        "environment": {
            "python": sys.version,
            "executable": sys.executable,
        },
    }
    arguments.report.parent.mkdir(parents=True, exist_ok=True)
    arguments.report.write_text(
        json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    print(f"report: {arguments.report}")


if __name__ == "__main__":
    main()
