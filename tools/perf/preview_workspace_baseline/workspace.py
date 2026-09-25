"""Drive the formal Workspace Preview composition for bounded observation.

The harness constructs the real ``WorkspaceWindow``, opens a Project through
the product entry, and issues transport intents on the real Program Monitor
controls (play/pause button clicks, the production seek/scrub entry points).
It owns only a scenario clock and the instrumentation; the product's own
5 ms pump timer remains the single playback scheduler. Running offscreen is
not formal GUI evidence.
"""

from __future__ import annotations

import os
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from pathlib import Path
import time
from types import TracebackType
from typing import Any, Callable

from time import perf_counter_ns

from instrumentation import PreviewChainInstrumentation
from sampling import PreviewObservation


_READY_TIMEOUT_MS = 20_000
_POLL_INTERVAL_S = 0.005


@dataclass(slots=True)
class ScenarioStateCounters:
    """App-owner interval counters accumulated from published Preview state."""

    late_video_drop: int = 0
    buffering_entries: int = 0
    frame_to_loading: int = 0
    loading_to_frame: int = 0
    diagnostics: dict[str, int] = field(default_factory=dict)
    start_position: Any = None
    end_position: Any = None
    final_status: str = ""
    final_visual: str = ""
    final_clock_kind: str = ""
    peak_buffered_video_frames: int = 0
    peak_prefetch_frames: int = 0


class WorkspacePreviewHarness(AbstractContextManager):
    """Own one real Workspace window and one bounded observation window."""

    def __init__(self, *, offscreen: bool = True) -> None:
        if offscreen:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        self._application = QApplication.instance() or QApplication([])
        self._window: Any = None
        self._preview_runtime: Any = None
        self._panel: Any = None
        self._observation: PreviewObservation | None = None
        self._instrumentation: PreviewChainInstrumentation | None = None
        self._state_counts = ScenarioStateCounters()
        self._last_dropped = 0
        self._last_diagnostics: tuple[str, ...] = ()
        self._last_status = ""
        self._last_visual = ""
        self._ready_ms: float | None = None
        self._play_request_ns: int | None = None
        self._play_start_pending = False
        self._loading_started_ns: int | None = None

    @property
    def application(self) -> Any:
        return self._application

    @property
    def ready_ms(self) -> float | None:
        return self._ready_ms

    def open(self, project_path: Path) -> None:
        from movix.ui.qt import WorkspaceWindow

        started = perf_counter_ns()
        self._window = WorkspaceWindow()
        self._window.resize(1920, 1080)
        self._window.show()
        self._window.open_project(project_path)
        self._wait_until_ready()
        self._ready_ms = (perf_counter_ns() - started) / 1_000_000

    def _wait_until_ready(self) -> None:
        deadline = time.monotonic() + _READY_TIMEOUT_MS / 1000
        while time.monotonic() < deadline:
            self._application.processEvents()
            preview_runtime = self._current_preview_runtime()
            if preview_runtime is not None:
                panel = preview_runtime.panel
                play = self._find_play_button(panel)
                if play is not None and play.isEnabled():
                    self._preview_runtime = preview_runtime
                    self._panel = panel
                    return
            time.sleep(_POLL_INTERVAL_S)
        raise RuntimeError("Workspace Preview did not become ready in time")

    def _current_preview_runtime(self) -> Any:
        window = self._window
        if window is None:
            return None
        runtime = window._current_runtime()
        if runtime is None:
            return None
        return runtime.preview_runtime

    def _find_play_button(self, panel: Any) -> Any:
        from PySide6.QtWidgets import QPushButton

        return panel.findChild(QPushButton, "movix-preview-play")

    @property
    def preview_runtime(self) -> Any:
        return self._preview_runtime

    @property
    def controller(self) -> Any:
        return self._preview_runtime.controller

    @property
    def coordinator(self) -> Any:
        return self._preview_runtime.coordinator

    def begin_observation(self, observation: PreviewObservation) -> None:
        """Install measurement wrappers before the runtime opens its session."""

        if self._observation is not None:
            raise RuntimeError("an observation window is already open")
        self._observation = observation
        self._instrumentation = PreviewChainInstrumentation(observation)
        self._instrumentation.install()

    def attach_runtime_observation(self) -> None:
        """Connect to the live runtime state and frame delivery signals."""

        if self._observation is None:
            raise RuntimeError("begin an observation window first")
        self._state_counts = ScenarioStateCounters()
        state = self.coordinator.state
        self._last_dropped = state.dropped_video_frames
        self._last_diagnostics = tuple(state.diagnostics)
        self._last_status = state.playback_status.value
        self._last_visual = state.visual_status.value
        self._state_counts.start_position = state.position
        self.controller.state_observed.connect(self._observe_state)
        if self._instrumentation is not None:
            self._instrumentation.attach_panel(self._panel)

    def end_observation_window(self) -> ScenarioStateCounters:
        if self._instrumentation is not None:
            self._instrumentation.uninstall()
            self._instrumentation = None
        try:
            self.controller.state_observed.disconnect(self._observe_state)
        except (RuntimeError, TypeError):
            pass
        self._observation = None
        return self._state_counts

    def _observe_state(self, state: Any) -> None:
        counters = self._state_counts
        dropped = state.dropped_video_frames
        if dropped > self._last_dropped:
            counters.late_video_drop += dropped - self._last_dropped
            self._last_dropped = dropped
        diagnostics = tuple(state.diagnostics)
        if diagnostics[: len(self._last_diagnostics)] != self._last_diagnostics:
            # A refresh can rebuild the diagnostic tuple; re-baseline instead
            # of double counting codes that were already observed.
            new_codes = diagnostics
        else:
            new_codes = diagnostics[len(self._last_diagnostics) :]
        for code in new_codes:
            counters.diagnostics[code] = counters.diagnostics.get(code, 0) + 1
        self._last_diagnostics = diagnostics
        status = state.playback_status.value
        if status == "buffering" and self._last_status != "buffering":
            counters.buffering_entries += 1
        visual = state.visual_status.value
        if visual == "loading" and self._last_visual == "frame":
            counters.frame_to_loading += 1
            self._loading_started_ns = perf_counter_ns()
        if visual == "frame" and self._last_visual == "loading":
            counters.loading_to_frame += 1
            if (
                self._observation is not None
                and self._loading_started_ns is not None
            ):
                self._observation.record_stage(
                    "loading_gap",
                    perf_counter_ns() - self._loading_started_ns,
                )
            self._loading_started_ns = None
        self._last_status = status
        self._last_visual = visual
        counters.end_position = state.position
        counters.final_status = status
        counters.final_visual = visual
        counters.final_clock_kind = state.clock_kind.value
        coordinator = self.coordinator
        if coordinator is not None:
            buffered = len(getattr(coordinator, "_video_frames", ()))
            if buffered > counters.peak_buffered_video_frames:
                counters.peak_buffered_video_frames = buffered
        decoder = getattr(self._preview_runtime, "_video_decoder", None)
        if decoder is not None:
            retained = getattr(decoder, "retained_prefetch_frames", 0)
            if retained > counters.peak_prefetch_frames:
                counters.peak_prefetch_frames = retained
        if (
            self._play_start_pending
            and visual == "frame"
            and state.requested_playing
        ):
            self._play_start_pending = False
            if self._observation is not None and self._play_request_ns is not None:
                self._observation.record_stage(
                    "play_start_to_first_frame",
                    perf_counter_ns() - self._play_request_ns,
                )

    def click_play(self) -> None:
        self._play_request_ns = perf_counter_ns()
        self._play_start_pending = True
        self._click("movix-preview-play")

    def click_pause(self) -> None:
        self._click("movix-preview-pause")

    def _click(self, object_name: str) -> None:
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QPushButton

        button = self._panel.findChild(QPushButton, object_name)
        if button is None:
            raise RuntimeError(f"Preview control {object_name!r} is missing")
        if not button.isEnabled():
            raise RuntimeError(f"Preview control {object_name!r} is disabled")
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    def seek(self, at: Any) -> None:
        self._preview_runtime._seek(at)

    def start_scrub(self) -> None:
        self._preview_runtime.start_scrub()

    def update_scrub(self, at: Any) -> None:
        self._preview_runtime.update_scrub(at)

    def release_scrub(self) -> None:
        self._preview_runtime.release_scrub()

    def run_scenario(
        self,
        *,
        run_ms: int,
        actions: tuple[tuple[int, Callable[[], None]], ...] = (),
    ) -> None:
        """Run the real event loop for ``run_ms`` while firing scenario intents.

        The tool's timer only paces user-intent actions and ends the window; it
        never drives transport or frames. The product's pump timer stays the
        only scheduler.
        """

        from PySide6.QtCore import QTimer

        ordered = sorted(actions, key=lambda item: item[0])
        start_ns = perf_counter_ns()

        def elapsed_ms() -> float:
            return (perf_counter_ns() - start_ns) / 1_000_000

        def fire(index: int) -> None:
            if index >= len(ordered):
                remaining = run_ms - elapsed_ms()
                QTimer.singleShot(max(0, int(remaining)), self._application.quit)
                return
            target_ms, action = ordered[index]
            delay = max(0, int(target_ms - elapsed_ms()))
            QTimer.singleShot(delay, lambda: _run_action(index, action))

        def _run_action(index: int, action: Callable[[], None]) -> None:
            action()
            fire(index + 1)

        fire(0)
        self._application.exec()

    def close(self) -> None:
        if self._instrumentation is not None:
            self._instrumentation.uninstall()
            self._instrumentation = None
        self._observation = None
        if self._window is not None:
            self._window.close()
        self._window = None
        self._preview_runtime = None
        self._panel = None
        self._application.processEvents()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()


__all__ = ["ScenarioStateCounters", "WorkspacePreviewHarness"]
