"""Drive the formal Workspace composition for the Preview memory ledger.

The harness opens the real ``WorkspaceWindow``, opens Projects through the
product entry, and issues transport and Timeline intents through the real
controls (Preview Play/Pause button, Preview playhead slider, Timeline zoom
buttons and horizontal scrollbar, project tab close button).  It owns only the
task clock and the sampling; the product's own pump timer stays the single
playback scheduler.

Running offscreen is regression and diagnostic evidence, not physical-window,
DPI, present, sound or GPU evidence.
"""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from fractions import Fraction
import math
import os
from pathlib import Path
import sys
import time
from types import TracebackType
from typing import Any

_POLL_INTERVAL_S = 0.005
_EPSILON_SECONDS = 1e-4


def repo_root() -> Path:
    return Path(__file__).resolve().parents[3]


def _ensure_import_paths() -> Path:
    root = repo_root()
    for candidate in (root / "src", root):
        text = str(candidate)
        if text not in sys.path:
            sys.path.insert(0, text)
    return root


@dataclass(frozen=True, slots=True)
class MediaIdentity:
    """Cheap physical identity of the measured material."""

    path: Path
    size_bytes: int
    modified_ns: int


def media_identity(path: Path) -> MediaIdentity:
    stat = path.stat()
    return MediaIdentity(path=path, size_bytes=stat.st_size, modified_ns=stat.st_mtime_ns)


def build_project(
    *,
    target: Path,
    media: Path,
    canvas: tuple[int, int],
    edit_rate_numerator: int,
    edit_rate_denominator: int,
    source_seconds: Fraction,
    full_scan: bool,
) -> dict[str, Any]:
    """Write one provisional or fully verified single-Clip Project file.

    ``full_scan=False`` mirrors the product import: a quick index commits
    ``FULL_SCAN_PENDING`` and the Workspace owns the background verification.
    """

    _ensure_import_paths()
    from movix.core import (
        Clip,
        ClipCompositing,
        ClipTransform,
        ConformPolicy,
        FrameRate,
        MediaPathFlavor,
        ProgramCanvas,
        ProgramSettings,
        Project,
        ProjectDocumentContext,
        Time,
        TimeRange,
        TrackKind,
        VideoElement,
        VideoStream,
        create_project_semantic_snapshot,
        frame_fit_scale,
    )
    from movix.core._project_codec import project_to_bytes
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        local_media_target,
        probe_local_media,
    )

    width, height = canvas
    probe = probe_local_media(
        media,
        cadence_probe_mode=(
            CadenceProbeMode.FULL_SCAN if full_scan else CadenceProbeMode.NONE
        ),
    )
    project = Project.create(
        name=target.stem,
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(edit_rate_numerator, edit_rate_denominator),
            ProgramCanvas(width, height, Fraction(1, 1)),
        ),
        project_id=f"project-{target.stem}",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-1",
        name=media.stem,
        semantic_media_target=local_media_target(media),
    )
    stream = next(
        candidate
        for candidate in asset.streams
        if isinstance(candidate, VideoStream)
    )
    # The admitted Core stream keeps time/binding/display facts; the coded
    # raster the probe just read is the placement geometry input here.
    probed_video = next(
        candidate
        for candidate in probe.streams
        if getattr(candidate, "coded_width_pixels", None) is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    duration = min(
        Time.seconds(source_seconds),
        stream.duration if stream.duration is not None else Time.seconds(source_seconds),
    )
    source_range = TimeRange(Time.zero(), duration)
    element = VideoElement(
        "clip-1-element",
        asset.id,
        stream.id,
        source_range,
        TimeRange(Time.zero(), duration),
        ConformPolicy.NONE,
    )
    clip = Clip(
        "clip-1",
        media.stem,
        TimeRange(Time.zero(), duration),
        (element,),
        primary_element_id=element.id,
        compositing=ClipCompositing(
            transform=ClipTransform(
                scale=_placement_scale(project, probed_video, frame_fit_scale)
            )
        ),
    )
    editor.insert_clip("track-v1", clip)
    create_project_semantic_snapshot(project)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, str(target).replace("\\", "/")
            ),
        )
    )
    return {
        "project_path": str(target),
        "canvas": [width, height],
        "edit_rate": [edit_rate_numerator, edit_rate_denominator],
        "clip_duration_seconds": float(duration.to_fraction()),
        "source_coded": [
            probed_video.coded_width_pixels,
            probed_video.coded_height_pixels,
        ],
        "source_pixel_aspect_ratio": str(probed_video.pixel_aspect_ratio),
        "display_transform": [
            stream.display_transform.rotation_degrees_cw,
            stream.display_transform.mirrored_horizontally,
        ],
        "clip_scale": float(clip.compositing.transform.scale),
        "validation_state": asset.validation.state.value,
    }


def _placement_scale(
    project: Any,
    probed_video: Any,
    frame_fit_scale: Any,
) -> Fraction:
    """Frame-fit scale of one source, from the facts the probe just proved.

    The product resolves this through ``movix.app.placement`` with a fresh
    media observation; this tool has the same coded raster, pixel aspect ratio
    and Core display transform in hand, so it applies the one public
    ``source_display_extent`` + ``frame_fit_scale`` rule instead of inventing a
    scale. The scale only changes composition cost, never the sampled canvas.
    """

    from movix.core import source_display_extent

    coded_width = probed_video.coded_width_pixels
    coded_height = probed_video.coded_height_pixels
    if not coded_width or not coded_height:
        return Fraction(1)
    extent = source_display_extent(
        int(coded_width),
        int(coded_height),
        probed_video.pixel_aspect_ratio or Fraction(1),
        probed_video.display_transform,
    )
    return frame_fit_scale(
        project.sequence.program_settings.canvas,
        extent,
    )


def build_empty_project(*, target: Path) -> Path:
    """Write one empty Project so the empty-Workspace phase is a real document."""

    _ensure_import_paths()
    from movix.core import (
        FrameRate,
        MediaPathFlavor,
        ProgramCanvas,
        ProgramSettings,
        Project,
        ProjectDocumentContext,
        create_project_semantic_snapshot,
    )
    from movix.core._project_codec import project_to_bytes

    project = Project.create(
        name="empty",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(30, 1), ProgramCanvas(1_920, 1_080, Fraction(1, 1))
        ),
        project_id="project-empty",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    create_project_semantic_snapshot(project)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS, str(target).replace("\\", "/")
            ),
        )
    )
    return target


class LedgerWorkspace(AbstractContextManager):
    """Own one real Workspace window and drive it through product intents."""

    def __init__(
        self,
        *,
        offscreen: bool,
        window_size: tuple[int, int],
        asset_id: str = "asset-1",
    ) -> None:
        _ensure_import_paths()
        if offscreen:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication

        self._application = QApplication.instance() or QApplication([])
        self._window_size = window_size
        self._asset_id = asset_id
        self._window: Any = None
        self._ready_ms: float | None = None

    @property
    def application(self) -> Any:
        return self._application

    @property
    def window(self) -> Any:
        return self._window

    @property
    def ready_ms(self) -> float | None:
        return self._ready_ms

    def open_window(self) -> None:
        if self._window is not None:
            return
        from movix.ui.qt import WorkspaceWindow

        window = WorkspaceWindow()
        window.resize(*self._window_size)
        window.show()
        self._window = window
        self.process_events()

    def process_events(self) -> None:
        self._application.processEvents()

    def run_events(self, seconds: float) -> None:
        """Run the real event loop for a bounded wall-clock window."""

        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self._application.processEvents()
            time.sleep(_POLL_INTERVAL_S)

    def open_project(self, path: Path, *, timeout_s: float = 90.0) -> None:
        self.open_window()
        started = time.monotonic()
        assert self._window.open_project(Path(path)) is not None
        self.wait_first_frame(timeout_s=timeout_s)
        self._ready_ms = (time.monotonic() - started) * 1000.0

    def current_runtime(self) -> Any:
        window = self._window
        if window is None:
            return None
        return window._current_runtime()

    def wait_first_frame(self, *, timeout_s: float = 90.0) -> None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            self._application.processEvents()
            runtime = self.current_runtime()
            if runtime is not None:
                state = runtime.preview_panel.av_state
                if (
                    state is not None
                    and state.error is None
                    and state.visual_status.value == "frame"
                ):
                    return
            time.sleep(_POLL_INTERVAL_S)
        raise RuntimeError("Preview never accepted a first frame")

    # -- product intents -------------------------------------------------

    def driver(self) -> Any:
        from tests.ui.support.semantic import WorkspaceDriver

        return WorkspaceDriver(self._window, application=self._application)

    def play(self) -> None:
        self._set_transport(playing=True)

    def pause(self) -> None:
        self._set_transport(playing=False)

    def _set_transport(
        self,
        *,
        playing: bool,
        timeout_s: float = 30.0,
    ) -> None:
        """Click the real Play/Pause control until the requested intent holds.

        The panel has one toggle button, so clicking it while the transport is
        already in the requested state would do the opposite.  The intent is
        therefore checked first, and the click is followed by a bounded wait on
        the published ``requested_playing`` fact.
        """

        preview = self.driver().preview()
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if preview.is_playing() == playing:
                self.process_events()
                return
            self._wait_transport_enabled(preview, playing=playing)
            if preview.is_playing() == playing:
                continue
            if playing:
                preview.click_play()
            else:
                preview.click_pause()
            if self._wait_transport_intent(
                preview, playing=playing, timeout_s=min(5.0, timeout_s)
            ):
                return
        raise RuntimeError(
            "Preview Play/Pause control never reached "
            f"requested_playing={playing}"
        )

    def _wait_transport_enabled(
        self,
        preview: Any,
        *,
        playing: bool,
        timeout_s: float = 20.0,
    ) -> None:
        """Wait for the real toggle to accept the next intent."""

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            enabled = (
                preview.root.play_enabled
                if playing
                else preview.root.pause_enabled
            )
            if enabled:
                return
            self._application.processEvents()
            time.sleep(_POLL_INTERVAL_S)
        raise RuntimeError("Preview Play/Pause control never became enabled")

    def _wait_transport_intent(
        self,
        preview: Any,
        *,
        playing: bool,
        timeout_s: float,
    ) -> bool:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            if preview.is_playing() == playing:
                return True
            self._application.processEvents()
            time.sleep(_POLL_INTERVAL_S)
        return False

    def seek_seconds(self, seconds: float) -> None:
        from movix.core import Time

        self.driver().preview().seek_to_time(Time.seconds(Fraction(seconds)))
        self.process_events()

    # -- verified playback ------------------------------------------------

    def transport_snapshot(self) -> dict[str, Any]:
        """The published transport facts used as playback evidence."""

        runtime = self.current_runtime()
        state = None if runtime is None else runtime.preview_panel.av_state
        if state is None:
            return {"known": False}
        return {
            "known": True,
            "position_seconds": state.position.to_fraction(),
            "frame_seconds": (
                None
                if state.frame is None
                else state.frame.presentation_time.to_fraction()
            ),
            "requested_playing": bool(state.requested_playing),
            "playback_status": state.playback_status.value,
            "visual_status": state.visual_status.value,
            "error": (
                None
                if state.error is None
                else f"{state.error.kind.value}/{state.error.code}"
            ),
        }

    def start_verified_playback(
        self,
        position_seconds: float = 0.0,
        *,
        timeout_s: float = 90.0,
    ) -> dict[str, Any]:
        """Start real playback from a defined position and prove it runs.

        The measurement may only begin after the transport reports playing,
        the program position advances and the Preview accepts a *new* frame.
        A position that merely moved because of a seek is not playback.
        """

        started = time.monotonic()
        before = self.transport_snapshot()
        self.pause()
        self.seek_seconds(position_seconds)
        frame_at = self.wait_accepted_frame(position_seconds, timeout_s=timeout_s)
        before_play = self.transport_snapshot()
        self.play()
        progress = self.wait_playback_progress(before_play, timeout_s=timeout_s)
        return {
            "position_seconds": round(position_seconds, 6),
            "wall_seconds": round(time.monotonic() - started, 3),
            "before": _json_snapshot(before),
            "frame_at_position": _json_snapshot(frame_at),
            "before_play": _json_snapshot(before_play),
            "first_progress": progress,
        }

    def replay_to_start(self, *, timeout_s: float = 90.0) -> dict[str, Any]:
        """Explicitly stop, replay the Clip from its start and prove it runs."""

        started = time.monotonic()
        before = self.transport_snapshot()
        self.pause()
        paused = self.transport_snapshot()
        verification = self.start_verified_playback(0.0, timeout_s=timeout_s)
        return {
            "reason": "next_window_would_pass_the_clip_end",
            "wall_seconds": round(time.monotonic() - started, 3),
            "before": _json_snapshot(before),
            "paused": _json_snapshot(paused),
            "verification": verification,
        }

    def wait_accepted_frame(
        self,
        position_seconds: float,
        *,
        timeout_s: float = 90.0,
        tolerance_seconds: float = 0.25,
    ) -> dict[str, Any]:
        """Wait until a paused Preview shows the frame at ``position_seconds``."""

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            self._application.processEvents()
            snapshot = self.transport_snapshot()
            if snapshot.get("known") and snapshot["error"] is None:
                frame = snapshot.get("frame_seconds")
                if (
                    snapshot["visual_status"] == "frame"
                    and frame is not None
                    and abs(float(frame) - position_seconds) <= tolerance_seconds
                ):
                    return snapshot
            time.sleep(_POLL_INTERVAL_S)
        raise RuntimeError(
            "Preview never accepted a frame at "
            f"{position_seconds:.3f}s after the seek"
        )

    def wait_playback_progress(
        self,
        before_play: dict[str, Any],
        *,
        timeout_s: float = 30.0,
    ) -> dict[str, Any]:
        """Prove playback started: playing, position advanced, new frame shown."""

        start_position = float(before_play.get("position_seconds", 0.0))
        start_frame = before_play.get("frame_seconds")
        started = time.monotonic()
        deadline = started + timeout_s
        while time.monotonic() < deadline:
            self._application.processEvents()
            snapshot = self.transport_snapshot()
            if not snapshot.get("known"):
                time.sleep(_POLL_INTERVAL_S)
                continue
            if snapshot["error"] is not None:
                raise RuntimeError(
                    "Preview reported an error while starting playback: "
                    f"{snapshot['error']}"
                )
            if snapshot["playback_status"] == "ended":
                raise RuntimeError(
                    "Preview reached the end of the Clip while starting playback"
                )
            position = float(snapshot["position_seconds"])
            frame = snapshot.get("frame_seconds")
            advanced = position > start_position + _EPSILON_SECONDS
            new_frame = frame is not None and (
                start_frame is None
                or float(frame) > float(start_frame) + _EPSILON_SECONDS
            )
            if (
                snapshot["requested_playing"]
                and snapshot["playback_status"] in ("playing", "buffering", "seeking")
                and advanced
                and new_frame
            ):
                return {
                    "latency_seconds": round(time.monotonic() - started, 3),
                    "start_position_seconds": round(start_position, 6),
                    "first_progress_position_seconds": round(position, 6),
                    "start_frame_seconds": (
                        None if start_frame is None else round(float(start_frame), 6)
                    ),
                    "first_progress_frame_seconds": round(float(frame), 6),
                    "playback_status": snapshot["playback_status"],
                }
            time.sleep(_POLL_INTERVAL_S)
        raise RuntimeError(
            "Preview never proved playback progress: no advancing position and "
            "no new accepted frame after clicking Play"
        )

    def zoom_timeline(self, steps: int) -> None:
        timeline = self.driver().timeline()
        for _ in range(abs(steps)):
            if steps > 0:
                timeline.click_zoom_in()
            else:
                timeline.click_zoom_out()
            self.process_events()

    def scroll_timeline(self, steps: int) -> None:
        timeline = self.driver().timeline()
        timeline.scroll_horizontal_steps(steps)
        self.process_events()

    def close_tab(self) -> None:
        self.driver().close_tab_with_discard(0)
        self.process_events()

    # -- owner state -----------------------------------------------------

    def _current_session(self) -> Any:
        window = self._window
        state = window.workspace.observe()
        tab = next((tab for tab in state.tabs if tab.is_current), None)
        if tab is None:
            return None
        return window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )

    def validation_state(self) -> str | None:
        session = self._current_session()
        if session is None:
            return None
        try:
            asset = session.observe().project.get_asset(self._asset_id)
        except Exception:
            return None
        return asset.validation.state.value

    def wait_validation(self, state: str, *, timeout_s: float) -> tuple[bool, float]:
        deadline = time.monotonic() + timeout_s
        started = time.monotonic()
        while time.monotonic() < deadline:
            self._application.processEvents()
            current = self.validation_state()
            if current == state:
                return True, (time.monotonic() - started) * 1000.0
            time.sleep(_POLL_INTERVAL_S)
        return False, (time.monotonic() - started) * 1000.0

    def transport(self) -> dict[str, Any]:
        runtime = self.current_runtime()
        if runtime is None:
            return {}
        state = runtime.preview_panel.av_state
        if state is None:
            return {}
        return {
            "position": str(state.position.to_fraction())[:24],
            "requested_playing": bool(state.requested_playing),
            "playback_status": state.playback_status.value,
            "visual_status": state.visual_status.value,
            "validation_state": self.validation_state(),
        }

    # -- lifecycle -------------------------------------------------------

    def close_window(self) -> None:
        window = self._window
        if window is None:
            return
        self._close_remaining_tabs(window)
        self._window = None
        try:
            window.close()
        finally:
            self._application.processEvents()

    def _close_remaining_tabs(self, window: Any) -> None:
        """Discard every remaining dirty tab before the window closes.

        Teardown must never raise the product's exit confirmation dialog: this
        tool does not impersonate a user answer for the aggregate Exit path.
        The ordinary tab close chain (keep-or-discard, then the recovery
        question) is the real product intent for a discarded task project.
        """

        from PySide6.QtWidgets import QTabWidget

        from tests.ui.support.semantic import WorkspaceDriver

        tabs = window.findChild(QTabWidget, "movix-project-tabs")
        if tabs is None:
            return
        driver = WorkspaceDriver(window, application=self._application)
        while tabs.count() > 0:
            driver.close_tab_with_discard(0)
            self._application.processEvents()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close_window()


def _json_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Make one transport snapshot JSON-safe without losing its facts."""

    record: dict[str, Any] = {}
    for key, value in snapshot.items():
        if isinstance(value, Fraction):
            record[key] = round(float(value), 6)
        else:
            record[key] = value
    return record


def canvas_from_text(text: str) -> tuple[int, int]:
    try:
        width_text, height_text = text.lower().split("x", 1)
        width, height = int(width_text), int(height_text)
    except (AttributeError, ValueError) as error:
        raise ValueError("canvas must be WIDTHxHEIGHT, for example 1920x1080") from error
    if width <= 0 or height <= 0:
        raise ValueError("canvas dimensions must be positive")
    return width, height


def fit_percent(peak_mb: float, reference_mb: float) -> float:
    """How far a peak is from a reference ceiling, in percent."""

    if reference_mb <= 0:
        return math.nan
    return round((peak_mb / reference_mb) * 100.0, 1)


__all__ = [
    "LedgerWorkspace",
    "MediaIdentity",
    "build_empty_project",
    "build_project",
    "canvas_from_text",
    "fit_percent",
    "media_identity",
    "repo_root",
]
