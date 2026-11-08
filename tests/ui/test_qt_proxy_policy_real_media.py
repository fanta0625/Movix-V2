"""Real user media through the real Workspace: proxy source switching.

This is the environment-specific acceptance path for the generic proxy policy.
It opens a real 3840x2088 screen recording in the formal ``WorkspaceWindow`` and
drives the formal Preview transport, the real Media Panel proxy control and the
one native executor. Every claim is read from accepted frames
(``AVPreviewFrame.decode_sources``) and from the transport's own published state;
nothing here calls the resolver directly to "prove" a source.

The proxy is not generated here: the test reuses the verified artefact produced
by ``tools/perf/proxy_policy_validation/main.py`` (about two minutes for this
4K/240 s source) and skips when that cache is absent. Rebuilding it inside a test
would make the suite depend on an encoder run, which is a separate task.

Offscreen evidence: this proves the decode-source switch, position progression,
frame delivery and Project invariants. It is not physical present, DPI, RHI or
audio evidence.
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import PlaybackStatus
from movix.core import (
    FrameRate,
    StreamKind,
    Time,
    TrackKind,
    VideoStream,
)

REAL_MEDIA = Path("C:/Users/xin/Videos/屏幕录制 2026-11-01 135759.mp4")
PROXY_CACHE = (
    Path(__file__).parents[2]
    / "tests"
    / ".tmp"
    / "proxy-policy"
    / "perf"
    / "proxies"
)

pytestmark = pytest.mark.skipif(
    not REAL_MEDIA.is_file()
    or not any(PROXY_CACHE.glob("*.proxy.json")),
    reason=(
        "the real 3840x2088 material and its verified proxy cache are not "
        "available on this host"
    ),
)


def _project(tmp_path: Path) -> Path:
    """One verified Asset + Clip for the real file (quick observation only)."""

    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        local_media_target,
        observe_media_target,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    target = local_media_target(str(REAL_MEDIA.resolve()))
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    probe = probe_local_media(
        REAL_MEDIA,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    observation = observe_media_target(
        "asset-real-uhd",
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    rate = next(
        (
            stream.frame_rate
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO and stream.frame_rate is not None
        ),
        FrameRate(30, 1),
    )
    project = make_empty_project(
        name="Real proxy policy",
        project_id="proxy-policy-real-media",
        edit_rate=ratio_rate(rate),
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-real-uhd",
        name="asset-real-uhd",
        semantic_media_target=target,
        expected_media_baseline=observation.revision_signature,
        confirmed_stream_ids=confirmed,
    )
    stream = next(
        value
        for value in asset.streams
        if isinstance(value, VideoStream) and value.binding is not None
    )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="v1", name="V1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "v1",
        video_clip(
            "clip-real-uhd",
            "asset-real-uhd",
            stream.id,
            duration=Time.seconds(4),
            timeline_start=Time.zero(),
        ),
    )
    path = tmp_path / "real-proxy-policy.movix"
    project.save_json(path)
    return path


def ratio_rate(rate: FrameRate) -> FrameRate:
    return FrameRate(int(rate.numerator), int(rate.denominator))


def _open(qt_application, project_path: Path):
    from movix.app import Workspace
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    workspace = Workspace(_proxy_cache_directory=PROXY_CACHE)
    window = WorkspaceWindow(workspace=workspace)
    window.resize(1_600, 900)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    return window, driver


def _preview_runtime(window):
    return window._current_runtime().preview_runtime


def _panel(window):
    return window._current_runtime().media_panel_runtime.panel


def _project_fingerprint(window):
    from movix.core import create_project_semantic_snapshot

    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )
    observation = session.observe()
    return (
        create_project_semantic_snapshot(observation.project),
        observation.editing.history,
        observation.state.project_revision,
        observation.state.is_dirty,
    )


class _TransportRecorder:
    """Records accepted frames and transport transitions on the real path."""

    def __init__(self, runtime) -> None:
        self._controller = runtime.controller
        self.frames: dict[tuple[object, ...], tuple[str, ...]] = {}
        self.positions: list[Time] = []
        self.buffering_entries = 0
        self.errors: list[str] = []
        self._last_frame = None
        self._was_buffering = False
        self._requested_playing = False
        self._controller.state_observed.connect(self._accept)

    def _accept(self, state) -> None:
        self.positions.append(state.position)
        if state.error is not None:
            self.errors.append(str(getattr(state.error, "code", state.error)))
        if state.requested_playing:
            self._requested_playing = True
        buffering = state.playback_status is PlaybackStatus.BUFFERING
        if self._requested_playing and buffering and not self._was_buffering:
            self.buffering_entries += 1
        self._was_buffering = buffering
        frame = state.frame
        if frame is None or frame is self._last_frame:
            return
        self._last_frame = frame
        self.frames[
            (frame.generation, frame.presentation_time, frame.raster_scale)
        ] = tuple(
            source.kind.value for source in frame.decode_sources
        )

    def close(self) -> None:
        try:
            self._controller.state_observed.disconnect(self._accept)
        except (RuntimeError, TypeError):
            pass

    def kinds(self) -> set[str]:
        return {kind for kinds in self.frames.values() for kind in kinds}

    def playback_summary(self) -> dict[str, object]:
        if not self.positions:
            return {"samples": 0}
        start = self.positions[0]
        end = self.positions[-1]
        return {
            "samples": len(self.positions),
            "advanced_seconds": float(
                (end - start).to_fraction()
            ),
            "frames": len(self.frames),
            "buffering_entries": self.buffering_entries,
            "errors": list(self.errors),
            "requested_playing": self._requested_playing,
        }


def _wait_frame(driver, recorder: _TransportRecorder, predicate, *, description):
    driver.wait_for(
        lambda: bool(recorder.frames) and any(
            predicate(identity, kinds)
            for identity, kinds in recorder.frames.items()
        ),
        description=description,
        observe=lambda: list(recorder.frames.values())[-5:],
        timeout_ms=60_000,
    )


def test_real_uhd_material_switches_between_proxy_and_original(
    qt_application,
    tmp_path: Path,
) -> None:
    project_path = _project(tmp_path)
    window = None
    recorder = None
    try:
        window, driver = _open(qt_application, project_path)
        before = _project_fingerprint(window)
        runtime = _preview_runtime(window)
        driver.wait_for(
            lambda: runtime.controller is not None,
            description="Preview controller of the opened Project",
            timeout_ms=60_000,
        )
        preview = driver.preview()
        driver.wait_for(
            preview.has_preview_image,
            description="first accepted Program frame",
            timeout_ms=120_000,
        )
        recorder = _TransportRecorder(runtime)

        # 1. AUTO: the generic policy hits and the resolver reuses the verified
        # proxy that already exists in the cache (no re-encode in this test).
        policy = window.workspace.proxy_policy
        tab = next(
            tab for tab in window.workspace.observe().tabs if tab.is_current
        )
        snapshot = policy.snapshot(tab.tab_id, "asset-real-uhd")
        assert snapshot.mode.value == "auto"
        assert snapshot.decision is not None
        assert snapshot.decision.generate is True
        assert [reason.value for reason in snapshot.decision.reasons] == [
            "spatial_load"
        ]
        assert window.workspace.proxy_generation_scheduler.diagnostics()[
            "started"
        ] == 0, "the verified proxy must be reused, not re-encoded"

        # A paused demand already decodes the proxy (no Project change).
        preview.seek_to_time(Time.seconds(Fraction(1, 2)))
        _wait_frame(
            driver,
            recorder,
            lambda identity, kinds: kinds == ("proxy",),
            description="paused accepted frame decoded from the proxy",
        )

        # 2. Continuous playback: position advances and new frames keep arriving.
        recorder.frames.clear()
        recorder.positions.clear()
        recorder.buffering_entries = 0
        recorder.errors.clear()
        preview.click_play()
        driver.wait_for(
            lambda: recorder.positions
            and (
                recorder.positions[-1] - recorder.positions[0]
            ).to_fraction()
            >= Fraction(3, 4),
            description="playback to advance at least 0.75 s",
            observe=lambda: recorder.playback_summary(),
            timeout_ms=90_000,
        )
        preview.click_pause()
        qt_application.processEvents()
        summary = recorder.playback_summary()
        assert summary["frames"] >= 15, summary
        assert summary["errors"] == [], summary
        assert recorder.kinds() == {"proxy"}, recorder.frames

        # 3. Scattered seeks: every accepted answer stays on the proxy.
        for target in (Fraction(4, 5), Fraction(3, 2), Fraction(2, 5)):
            recorder.frames.clear()
            preview.seek_to_time(Time.seconds(target))
            _wait_frame(
                driver,
                recorder,
                lambda identity, kinds, target=target: (
                    kinds == ("proxy",)
                    and abs(
                        identity[1].to_fraction() - target
                    )
                    <= Fraction(1, 30) + Fraction(1, 1000)
                ),
                description=f"accepted proxy frame at {float(target):.2f}s",
            )

        # 4. OFF: the same demand is re-resolved to the original media.
        media = driver.media_panel()
        media.select_asset("asset-real-uhd")
        driver.wait_for(
            lambda: media.selected_asset_ids() == ("asset-real-uhd",),
            description="real Asset selection",
        )
        recorder.frames.clear()
        media.click_proxy_mode("off")
        preview.seek_to_time(Time.seconds(Fraction(1, 1)))
        _wait_frame(
            driver,
            recorder,
            lambda identity, kinds: kinds == ("original",),
            description="accepted frame decoded from the original after OFF",
        )

        # 5. Back to AUTO: a new demand decodes the verified proxy again.
        recorder.frames.clear()
        media.click_proxy_mode("auto")
        preview.seek_to_time(Time.seconds(Fraction(6, 5)))
        _wait_frame(
            driver,
            recorder,
            lambda identity, kinds: kinds == ("proxy",),
            description="accepted frame decoded from the proxy after AUTO",
        )

        assert _project_fingerprint(window) == before
    finally:
        if recorder is not None:
            recorder.close()
        if window is not None:
            try:
                from tests.ui.support import WorkspaceDriver

                WorkspaceDriver(
                    window, application=qt_application
                ).close_tab_with_discard(0)
            finally:
                qt_application.processEvents()
