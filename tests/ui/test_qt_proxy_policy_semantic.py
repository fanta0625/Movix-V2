"""Real Workspace proxy policy: auto / force / off through the product controls.

The Media Panel control is the real Qt entry: one QAction per mode, applied to
the current selection. Everything below is the product path - the session policy
owner, the one generation scheduler, the one decode-source resolver and the real
Program Preview adapter - so these cases prove the wiring, not a helper.

Session-only means: no Project, history, dirty, revision, recovery or Export
state changes, and closing the label drops the choice.
"""

from __future__ import annotations

import importlib.util
from fractions import Fraction
from pathlib import Path

import pytest

from movix.app import (
    ProxyGenerationScheduler,
    ProxyPolicyOwner,
    ProxySourceContext,
)
from movix.core import (
    FrameRate,
    StreamKind,
    Time,
    TrackKind,
    VideoStream,
)
from movix.media import ProxyMode
from movix.media._native import load_native_module

PYAV_AVAILABLE = importlib.util.find_spec("av") is not None
NATIVE_AVAILABLE = importlib.util.find_spec("movix._native") is not None
MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
SMALL_FIXTURE = MEDIA_ROOT / "preview_25fps.mp4"

# The real, non-standard UHD shape this policy exists for: 3840x2088 is not
# standard UHD (3840x2160) and was silently skipped by the old pixel threshold.
NONSTANDARD_UHD = (3840, 2088)

pytestmark = pytest.mark.skipif(
    not PYAV_AVAILABLE,
    reason="PyAV is required to observe and generate proxy media",
)

native_required = pytest.mark.skipif(
    not NATIVE_AVAILABLE,
    reason="The native Preview executor is not available",
)


def _write_nonstandard_uhd_fixture(path: Path) -> Path:
    """A short 3840x2088 H.264 clip: non-standard UHD, long-ish GOP."""

    import av

    if path.exists():
        return path
    width, height = NONSTANDARD_UHD
    container = av.open(
        str(path), mode="w", format="mp4", options={"movflags": "+faststart"}
    )
    stream = container.add_stream("h264", rate=30)
    stream.width = width
    stream.height = height
    stream.pix_fmt = "yuv420p"
    stream.options = {"g": "8", "preset": "veryfast", "crf": "30"}
    for index in range(30):
        frame = av.VideoFrame(width, height, "yuv420p")
        for plane in range(3):
            frame.planes[plane].update(
                bytes([(index * 20 + plane * 40) % 256])
                * frame.planes[plane].buffer_size
            )
        frame.pts = index
        frame.time_base = Fraction(1, 30)
        for packet in stream.encode(frame):
            container.mux(packet)
    for packet in stream.encode(None):
        container.mux(packet)
    container.close()
    return path


def _media_target(path: Path):
    from tests.core.support import local_media_target

    return local_media_target(path)


def _project(tmp_path: Path, media_path: Path, *, asset_id: str) -> Path:
    """One fully verified Asset whose baseline matches its real observation."""

    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        observe_media_target,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    target = _media_target(media_path)
    location = MediaLocationObservation(
        target.normalized_absolute_path,
        MediaUriKind.ABSOLUTE_LOCAL,
        target.resolved_location_key,
    )
    probe = probe_local_media(
        media_path,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    observation = observe_media_target(
        asset_id,
        target,
        location=location,
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )
    confirmed = tuple(
        f"video-stream-{stream.container_stream_index}"
        for stream in probe.streams
        if stream.kind is StreamKind.VIDEO
    )
    video_rate = next(
        (
            stream.frame_rate
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO
            and stream.frame_rate is not None
        ),
        FrameRate(25, 1),
    )
    project = make_empty_project(
        name="Proxy policy workspace",
        project_id=f"proxy-policy-{asset_id}",
        edit_rate=video_rate,
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name=asset_id,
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
    clip_duration = stream.duration
    if clip_duration is None or clip_duration > Time.seconds(2):
        clip_duration = Time.seconds(2)
    editor.insert_clip(
        "v1",
        video_clip(
            f"clip-{asset_id}",
            asset_id,
            stream.id,
            duration=clip_duration,
            timeline_start=Time.zero(),
        ),
    )
    path = tmp_path / f"{asset_id}.movix"
    project.save_json(path)
    return path


def _open_workspace(qt_application, project_path: Path, *, encoder=None):
    from movix.app import Workspace
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    workspace = Workspace(
        _proxy_cache_directory=project_path.parent / "proxies"
    )
    if encoder is not None:
        workspace._proxy_generation_scheduler = ProxyGenerationScheduler(
            workspace.proxy_generation_scheduler.proxy_owner,
            encoder=encoder,
        )
    window = WorkspaceWindow(workspace=workspace)
    window.resize(1_600, 900)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    return window, driver


def _panel(window):
    return window._current_runtime().media_panel_runtime.panel


def _runtime(window):
    return window._current_runtime().media_panel_runtime


def _row(window, asset_id: str):
    return next(
        projection
        for projection in _panel(window).projections
        if projection.asset_id == asset_id
    )


def _trigger_mode(driver, window, asset_id: str, mode: str) -> None:
    """Select the card and activate the real Media Panel proxy action."""

    media = driver.media_panel()
    media.select_asset(asset_id)
    driver.wait_for(
        lambda: media.selected_asset_ids() == (asset_id,),
        description="Media Panel selection",
        observe=lambda: media.selected_asset_ids(),
    )
    media.click_proxy_mode(mode)
    driver.wait_for(
        lambda: media.proxy_mode_label().endswith(
            {"force": "Generate", "off": "Off", "auto": "Auto"}[mode]
        ),
        description=f"proxy control to show {mode}",
        observe=lambda: media.proxy_mode_label(),
    )


def _proxy_modes(window) -> dict[str, str]:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    policy = window.workspace.proxy_policy
    return {
        asset_id: policy.mode_for(tab.tab_id, asset_id).value
        for asset_id in ("asset-small", "asset-uhd")
    }


def _project_state(window):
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


def _resolve(window, asset_id: str, media_path: Path, mode: ProxyMode):
    from movix.app.runtime_decode_source import decode_stream_facts

    from tests.ui.test_qt_timeline_filmstrip_proxy_semantic import _observe

    observation = _observe(media_path, asset_id=asset_id)
    facts = decode_stream_facts(observation, asset_id=asset_id)[0]
    return window.workspace.decode_source_resolver.bind(
        facts.request(
            original_path=media_path,
            required_start=Fraction(0),
            proxy_mode=mode,
        )
    )


def _context(
    media_path: Path,
    scope: str,
    *,
    asset_id: str = "asset-small",
) -> ProxySourceContext:
    """The proxy context one label holds for the shared media file."""

    from movix.app.proxy_policy import proxy_context_from_stream_facts
    from movix.app.runtime_decode_source import decode_stream_facts

    from tests.ui.test_qt_timeline_filmstrip_proxy_semantic import _observe

    observation = _observe(media_path, asset_id=asset_id)
    facts = decode_stream_facts(observation, asset_id=asset_id)[0]
    return proxy_context_from_stream_facts(
        scope=scope,
        target=media_path,
        stream=facts,
    )


def _close(window, qt_application) -> None:
    try:
        from tests.ui.support import WorkspaceDriver

        WorkspaceDriver(
            window, application=qt_application
        ).close_tab_with_discard(0)
    finally:
        qt_application.processEvents()


def _gated_encoder(started, release):
    """A real proxy encoder that only runs after the test releases it.

    The gate makes the ordering deterministic: the Preview answers from the
    original media while the proxy is still generating, and the release happens
    with no further user interaction.
    """

    from movix.media import generate_proxy_media

    def encoder(plan, cancel) -> None:
        started.set()
        while not release.is_set() and not cancel.is_set():
            release.wait(0.01)
        if cancel.is_set():
            return
        generate_proxy_media(plan, cancel_event=cancel)

    return encoder


def _preview_frame_sources(window) -> tuple[str, ...]:
    """Physical decode sources of the frame the monitor currently presents."""

    preview = window._current_runtime().preview_runtime.panel
    state = preview.av_state
    if state is None or state.frame is None:
        return ()
    return tuple(source.kind.value for source in state.frame.decode_sources)


def _preview_panel(window):
    return window._current_runtime().preview_runtime.panel


def _preview_frame_assets(window) -> tuple[str, ...]:
    """Assets of the contributions the monitor currently presents."""

    preview = window._current_runtime().preview_runtime.panel
    state = preview.av_state
    if state is None or state.video_request is None:
        return ()
    return tuple(layer.asset_id for layer in state.video_request.layers)


def _count_decode_source_refreshes(monkeypatch, window) -> list:
    """Record every refresh this tab's Preview really submitted.

    The adapter entry is wrapped, not replaced: the demand still travels the
    production path, and an unrelated failure in the refresh would still fail
    the case.
    """

    refreshed: list = []
    adapter = window._current_runtime().preview_runtime._video_decoder
    original = adapter.request_refreshed

    def counting(request):
        refreshed.append(request)
        return original(request)

    monkeypatch.setattr(adapter, "request_refreshed", counting)
    return refreshed


def _current_scope(window) -> str:
    state = window.workspace.observe()
    return next(tab for tab in state.tabs if tab.is_current).tab_id


def _two_clip_project(
    tmp_path: Path,
    clips: tuple[tuple[str, Path], ...],
    *,
    overlapping: bool = False,
) -> Path:
    """One Program with either sequential or simultaneous Clips.

    Sequential (default): the Program *observes* every Asset while the playhead
    is only on the first one, which is exactly the shape a decode-source
    notification has to respect. ``overlapping`` puts every Clip on its own
    MEDIA track at the Program start instead, so the current demand carries all
    of them at once (the interleaved-READY shape).
    """

    from movix.core import TrackKind
    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        import_probed_asset,
        observe_media_target,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    probes = []
    for asset_id, media_path in clips:
        target = _media_target(media_path)
        probes.append(
            (
                asset_id,
                media_path,
                target,
                MediaLocationObservation(
                    target.normalized_absolute_path,
                    MediaUriKind.ABSOLUTE_LOCAL,
                    target.resolved_location_key,
                ),
                probe_local_media(
                    media_path,
                    cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
                ),
            )
        )
    first_rate = next(
        (
            stream.frame_rate
            for _asset, _path, _target, _location, probe in probes
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO
            and stream.frame_rate is not None
        ),
        FrameRate(25, 1),
    )
    project = make_empty_project(
        name="Two clip proxy workspace",
        project_id="proxy-policy-two-clips",
        edit_rate=first_rate,
    )
    editor = project.edit_timeline(project.timeline.id)
    track_ids = (
        tuple(f"v{index + 1}" for index in range(len(probes)))
        if overlapping
        else ("v1",)
    )
    for track_id in track_ids:
        editor.add_track(
            track_id=track_id,
            name=track_id.upper(),
            kind=TrackKind.MEDIA,
        )
    cursor = Time.zero()
    for index, (asset_id, media_path, target, location, probe) in enumerate(
        probes
    ):
        observation = observe_media_target(
            asset_id,
            target,
            location=location,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        )
        confirmed = tuple(
            f"video-stream-{stream.container_stream_index}"
            for stream in probe.streams
            if stream.kind is StreamKind.VIDEO
        )
        asset = import_probed_asset(
            project,
            probe,
            asset_id=asset_id,
            name=asset_id,
            semantic_media_target=target,
            expected_media_baseline=observation.revision_signature,
            confirmed_stream_ids=confirmed,
        )
        stream = next(
            value
            for value in asset.streams
            if isinstance(value, VideoStream) and value.binding is not None
        )
        duration = stream.duration
        if duration is None or duration > Time.seconds(1):
            duration = Time.seconds(1)
        target_track = track_ids[index] if overlapping else "v1"
        editor.insert_clip(
            target_track,
            video_clip(
                f"clip-{asset_id}",
                asset_id,
                stream.id,
                duration=duration,
                timeline_start=Time.zero() if overlapping else cursor,
            ),
        )
        cursor = cursor + duration
    path = tmp_path / "two-clips.movix"
    project.save_json(path)
    return path


def test_a_finished_proxy_re_answers_the_frame_on_screen(
    qt_application,
    tmp_path: Path,
) -> None:
    """A proxy that becomes usable takes over without any user interaction.

    A proxy becoming usable cannot change the Program demand, so the Preview
    must re-submit the *same* demand against the new decode source. Otherwise a
    paused Program keeps waiting for an original-media decode that the finished
    proxy has already made unnecessary.
    """

    from threading import Event

    started = Event()
    release = Event()
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="the proxy generation to start",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        driver.preview().click_next_frame()
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="accepted Preview frame decoded from the original",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        before = _project_state(window)

        release.set()
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_ready",
            description="the generated proxy becomes ready",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        # No click, no seek and no policy change: only the finished proxy.
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("proxy",),
            description="accepted Preview frame re-answered from the proxy",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        # The switch is a runtime decode-source fact only.
        assert _project_state(window) == before
    finally:
        release.set()
        if window is not None:
            _close(window, qt_application)

def test_a_ready_proxy_takes_over_only_the_clip_it_belongs_to(
    qt_application,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A finished proxy re-answers the frame only if it is part of that frame.

    The Program observes every Asset it references, but a proxy that became
    ready for a Clip the playhead is not on is no decode-source change for the
    current demand: re-submitting that demand would cancel and restart the
    decode of the picture the user is watching for nothing.
    """

    from threading import Event

    started = Event()
    release = Event()
    home_media = _write_nonstandard_uhd_fixture(tmp_path / "home-3840x2088.mp4")
    away_media = _write_nonstandard_uhd_fixture(tmp_path / "away-3840x2088.mp4")
    project_path = _two_clip_project(
        tmp_path,
        (("asset-home", home_media), ("asset-away", away_media)),
    )
    window = None
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="a proxy generation to start",
            observe=lambda: _row(window, "asset-home").status_text,
            timeout_ms=120_000,
        )
        # The playhead is at the Program start, i.e. on the first Clip only.
        driver.wait_for(
            lambda: _preview_frame_assets(window) == ("asset-home",),
            description="accepted Preview frame of the first Clip",
            observe=lambda: _preview_frame_assets(window),
            timeout_ms=60_000,
        )
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="accepted Preview frame decoded from the original",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        before = _project_state(window)
        refreshed = _count_decode_source_refreshes(monkeypatch, window)

        # Both Assets' proxies become ready (the scheduler runs one encode at a
        # time). The current Clip's takeover is observed only after both
        # notifications were delivered, so a refresh caused by the unrelated
        # one would have happened by then.
        release.set()
        driver.wait_for(
            lambda: _row(window, "asset-away").status_token == "proxy_ready",
            description="the unrelated Clip's proxy becomes ready",
            observe=lambda: _row(window, "asset-away").status_text,
            timeout_ms=120_000,
        )
        driver.wait_for(
            lambda: _row(window, "asset-home").status_token == "proxy_ready",
            description="the current Clip's proxy becomes ready",
            observe=lambda: _row(window, "asset-home").status_text,
            timeout_ms=120_000,
        )
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("proxy",),
            description="accepted Preview frame re-answered from the proxy",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )

        # Exactly one refresh: the one the current Clip's own READY asked for.
        # A refresh caused by the unrelated READY would carry the same demand
        # value (the current frame), so only the count can show it happened.
        assert len(refreshed) == 1
        assert {
            request.top_layer.asset_id for request in refreshed
        } == {"asset-home"}
        assert _preview_frame_assets(window) == ("asset-home",)
        assert _project_state(window) == before
    finally:
        release.set()
        if window is not None:
            _close(window, qt_application)


def _deliver_queued_notifications(qt_application) -> None:
    """Run every already-queued slot call (the generation worker's READY)."""

    from PySide6.QtCore import QCoreApplication, QEvent

    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall.value)
    qt_application.processEvents()


def test_a_repeated_ready_notification_does_not_resubmit_the_demand(
    qt_application,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A READY of a source already on screen is not a decode-source change.

    The scheduler republishes ``ready`` whenever a consumer re-asks for the same
    verified artefact. That is a status projection, not a new file, so the tab
    must not turn it into a re-submission of the frame it already shows.
    """

    from threading import Event

    from movix.app.proxy_policy import ProxyTriggerReason

    started = Event()
    release = Event()
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="the proxy generation to start",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="accepted Preview frame decoded from the original",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        refreshed = _count_decode_source_refreshes(monkeypatch, window)
        release.set()
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("proxy",),
            description="accepted Preview frame decoded from the proxy",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=120_000,
        )
        after_takeover = len(refreshed)
        assert after_takeover >= 1
        before = _project_state(window)

        policy = window.workspace.proxy_policy
        # Ask for the same verified artefact again: the scheduler republishes
        # ``ready`` without any policy change of this label.
        policy.request_for(
            _context(media_path, _current_scope(window)),
            reason=ProxyTriggerReason.USER_FORCE,
        )
        # Deliver every queued notification, then look at what it did.
        _deliver_queued_notifications(qt_application)

        assert len(refreshed) == after_takeover
        # The picture and the Program are untouched by the repeat.
        assert _preview_frame_sources(window) == ("proxy",)
        assert _project_state(window) == before
    finally:
        release.set()
        if window is not None:
            _close(window, qt_application)


def test_auto_is_the_default_and_generates_a_non_standard_uhd_proxy(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    try:
        window, driver = _open_workspace(qt_application, project_path)
        before = _project_state(window)
        assert _panel(window).proxy_mode_projection()[1] == "Proxy: Auto"
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_ready",
            description="Media Panel to project the auto-generated proxy",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        policy = window.workspace.proxy_policy
        state = window.workspace.observe()
        tab = next(tab for tab in state.tabs if tab.is_current)
        snapshot = policy.snapshot(tab.tab_id, "asset-uhd")
        assert snapshot.mode is ProxyMode.AUTO
        assert snapshot.requested_reason == "spatial_load"
        assert window.workspace.proxy_generation_scheduler.diagnostics()[
            "completed"
        ] == 1
        # The proxy artefact is verified and the resolver uses it for the same
        # revision; the Project is untouched.
        resolved = _resolve(window, "asset-uhd", media_path, ProxyMode.AUTO)
        assert resolved.is_proxy is True
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


@native_required
def test_the_accepted_preview_frame_reports_the_proxy_decode_source(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    try:
        window, driver = _open_workspace(qt_application, project_path)
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_ready",
            description="proxy media ready",
            timeout_ms=120_000,
        )
        preview = window._current_runtime().preview_runtime.panel
        # Ask the real monitor for a frame; the resolver now has a proxy.
        driver.preview().click_next_frame()
        driver.wait_for(
            lambda: preview.av_state is not None
            and preview.av_state.frame is not None
            and any(
                source.kind.value == "proxy"
                for source in preview.av_state.frame.decode_sources
            ),
            description="accepted Preview frame decoded from the proxy",
            observe=lambda: None
            if preview.av_state is None or preview.av_state.frame is None
            else [
                (source.asset_id, source.kind.value)
                for source in preview.av_state.frame.decode_sources
            ],
            timeout_ms=60_000,
        )
    finally:
        if window is not None:
            _close(window, qt_application)


def test_force_then_off_switches_a_cheap_source_back_to_the_original(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = SMALL_FIXTURE.resolve()
    project_path = _project(tmp_path, media_path, asset_id="asset-small")
    window = None
    try:
        window, driver = _open_workspace(qt_application, project_path)
        before = _project_state(window)
        # AUTO predicts this small H.264 source as lightweight: no proxy.
        assert _row(window, "asset-small").status_token == "match"
        assert _proxy_modes(window)["asset-small"] == "auto"
        _trigger_mode(driver, window, "asset-small", "force")
        driver.wait_for(
            lambda: _row(window, "asset-small").status_token == "proxy_ready",
            description="forced proxy to become ready",
            timeout_ms=120_000,
        )
        policy = window.workspace.proxy_policy
        state = window.workspace.observe()
        tab = next(tab for tab in state.tabs if tab.is_current)
        assert policy.snapshot(tab.tab_id, "asset-small").requested_reason == (
            "user_force"
        )
        forced = _resolve(window, "asset-small", media_path, ProxyMode.AUTO)
        assert forced.is_proxy is True
        payload = forced.path
        assert payload is not None and payload.exists()

        _trigger_mode(driver, window, "asset-small", "off")
        driver.wait_for(
            lambda: _row(window, "asset-small").status_token == "proxy_off",
            description="Media Panel to project the proxy-off policy",
            observe=lambda: _row(window, "asset-small").status_text,
        )
        assert _row(window, "asset-small").status_text == (
            "Proxy off, using original media"
        )
        off = _resolve(window, "asset-small", media_path, ProxyMode.OFF)
        assert off.is_proxy is False
        assert off.path == media_path
        assert off.fallback_reason.value == "proxy_disabled"
        # Turning the consumer off never deletes the artefact of other labels.
        assert payload.exists() is True
        # No Project, history, dirty or revision change was involved.
        assert _project_state(window) == before
        assert _proxy_modes(window)["asset-small"] == "off"
    finally:
        if window is not None:
            _close(window, qt_application)


def test_the_mode_is_session_only_and_resets_when_the_label_closes(
    qt_application,
    tmp_path: Path,
) -> None:
    media_path = SMALL_FIXTURE.resolve()
    project_path = _project(tmp_path, media_path, asset_id="asset-small")
    window = None
    try:
        window, driver = _open_workspace(qt_application, project_path)
        before = _project_state(window)
        _trigger_mode(driver, window, "asset-small", "off")
        assert _proxy_modes(window)["asset-small"] == "off"
        assert _project_state(window) == before
        # Reopening the same file starts from the default policy again.
        _close(window, qt_application)
        reopened, reopen_driver = _open_workspace(
            qt_application, project_path
        )
        window = reopened
        assert _panel(window).proxy_mode_projection()[1] == "Proxy: Auto"
        state = window.workspace.observe()
        tab = next(tab for tab in state.tabs if tab.is_current)
        assert (
            window.workspace.proxy_policy.mode_for(
                tab.tab_id, "asset-small"
            ).value
            == "auto"
        )
        del reopen_driver
    finally:
        if window is not None:
            _close(window, qt_application)


def test_two_labels_share_one_encode_and_off_keeps_the_shared_job(
    qt_application,
    tmp_path: Path,
) -> None:
    """One original + one spec is one encode across labels.

    A label turning its proxy policy off withdraws only its own interest; the
    other label's shared work keeps running and finishes.
    """

    media_path = SMALL_FIXTURE.resolve()
    project_path = _project(tmp_path, media_path, asset_id="asset-small")
    second_project = tmp_path / "second" / "asset-small.movix"
    second_project.parent.mkdir(parents=True, exist_ok=True)
    second_project.write_bytes(project_path.read_bytes())
    window = None
    try:
        window, driver = _open_workspace(qt_application, project_path)
        assert window.open_project(second_project) is not None
        driver.wait_for(
            lambda: len(window.workspace.observe().tabs) == 2,
            description="second label to open",
        )
        policy: ProxyPolicyOwner = window.workspace.proxy_policy
        scheduler = window.workspace.proxy_generation_scheduler
        scopes = [tab.tab_id for tab in window.workspace.observe().tabs]
        for scope in scopes:
            policy.set_mode(
                scope,
                "asset-small",
                ProxyMode.FORCE,
                context=_context(media_path, scope),
            )
        driver.wait_for(
            lambda: scheduler.diagnostics()["shared_requests"] >= 1
            or scheduler.diagnostics()["completed"] >= 1,
            description="both labels to share one encode",
        )
        policy.set_mode(scopes[0], "asset-small", ProxyMode.OFF)
        # The other label's interest keeps the artefact/job for this binding.
        driver.wait_for(
            lambda: scheduler.status("asset-small").state.value == "ready",
            description="shared proxy to finish for the remaining label",
            timeout_ms=120_000,
        )
        assert scheduler.diagnostics()["completed"] == 1
    finally:
        if window is not None:
            try:
                window.close()
            finally:
                qt_application.processEvents()


def test_a_failed_proxy_is_retried_from_the_media_panel(
    qt_application,
    tmp_path: Path,
) -> None:
    """A failed generation is a retryable state, not a dead end.

    The Media Panel entry re-asks the one policy owner with its own typed
    reason; the second attempt reaches READY, Preview takes the proxy over
    without any seek, and neither attempt touched the Project.
    """

    from movix.media import (
        PROXY_GENERATION_ENCODE_FAILED,
        ProxyGenerationError,
        generate_proxy_media,
    )

    attempts: list = []

    def flaky_encoder(plan, cancel) -> None:
        attempts.append(plan)
        if len(attempts) == 1:
            raise ProxyGenerationError(PROXY_GENERATION_ENCODE_FAILED)
        generate_proxy_media(plan, cancel_event=cancel)

    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=flaky_encoder,
        )
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_failed",
            description="the first generation to fail visibly",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        # The original media answered the demand while the generation ran and
        # still does after the failure.
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="accepted Preview frame decoded from the original",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        # Falling back to the original media is never silent: the diagnostics
        # readout carries the typed provenance and the reason the proxy was not
        # used.
        diagnostics = _preview_panel(window).diagnostics_text
        assert "decode_source=asset-uhd:original" in diagnostics
        assert "fallback=proxy_failed" in diagnostics
        assert "decision=original_fallback" in diagnostics
        media = driver.media_panel()
        media.select_asset("asset-uhd")
        driver.wait_for(
            media.proxy_retry_enabled,
            description="the Media Panel retry entry to become reachable",
            observe=media.proxy_retry_enabled,
        )
        before = _project_state(window)

        media.click_proxy_retry()
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_ready",
            description="the retried generation to become ready",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        # No seek, no mode change, no re-import: the finished proxy re-answers.
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("proxy",),
            description="accepted Preview frame re-answered from the proxy",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        assert len(attempts) == 2
        policy = window.workspace.proxy_policy
        snapshot = policy.snapshot(_current_scope(window), "asset-uhd")
        assert snapshot.requested_reason == "user_retry"
        diagnostics = _preview_panel(window).diagnostics_text
        assert "decode_source=asset-uhd:proxy" in diagnostics
        assert "fallback=none" in diagnostics
        # A verified proxy has nothing left to retry.
        driver.wait_for(
            lambda: media.proxy_retry_enabled() is False,
            description="the retry entry to close after READY",
            observe=media.proxy_retry_enabled,
        )
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


def test_a_repeated_ready_does_not_restart_the_refresh_it_already_asked_for(
    qt_application,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A second READY of the same artefact during the refresh is not new work.

    The refresh itself is deliberately parked at the decode port in this case,
    so the picture cannot arrive from the proxy in between: the only thing that
    can keep the refresh count at one is the tab's own demand identity. The
    suppressed request is one-shot and bounded to that demand, so closing the
    label drops it instead of leaving a pending refresh behind.
    """

    from threading import Event

    from movix.app.proxy_policy import ProxyTriggerReason

    started = Event()
    release = Event()
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    project_path = _project(tmp_path, media_path, asset_id="asset-uhd")
    window = None
    window_closed = False
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="the proxy generation to start",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="accepted Preview frame decoded from the original",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        adapter = window._current_runtime().preview_runtime._video_decoder
        submitted: list = []

        def parked(request):
            submitted.append(request)

        monkeypatch.setattr(adapter, "request_refreshed", parked)
        release.set()
        driver.wait_for(
            lambda: len(submitted) == 1,
            description="the finished proxy to re-ask the current demand once",
            observe=lambda: len(submitted),
            timeout_ms=120_000,
        )
        policy = window.workspace.proxy_policy
        context = _context(
            media_path,
            _current_scope(window),
            asset_id="asset-uhd",
        )
        # The scheduler republishes READY whenever a consumer re-asks for the
        # same verified artefact: a status projection, not a new file.
        policy.request_for(
            context,
            reason=ProxyTriggerReason.USER_FORCE,
        )
        policy.request_for(
            context,
            reason=ProxyTriggerReason.USER_FORCE,
        )
        _deliver_queued_notifications(qt_application)
        driver.process_events()
        assert len(submitted) == 1
        assert _preview_frame_sources(window) == ("original",)

        # The guard is bounded to this tab and this demand: the parked refresh
        # is the only one this label may leave behind, and closing the label
        # drops it together with the rest of the runtime state.
        preview_runtime = window._current_runtime().preview_runtime
        assert "asset-uhd" in preview_runtime._proxy_refresh_issued
        assert window.close_current() is True
        driver.process_events()
        assert preview_runtime._proxy_refresh_issued == {}
        window_closed = True
    finally:
        release.set()
        if window is not None and not window_closed:
            _close(window, qt_application)


def _runtime_frame_sources(runtime) -> tuple[str, ...]:
    """Physical decode sources of one (possibly inactive) label's picture."""

    state = runtime.preview_runtime.panel.av_state
    if state is None or state.frame is None:
        return ()
    return tuple(source.kind.value for source in state.frame.decode_sources)


def test_a_ready_proxy_reaches_the_label_that_switched_away(
    qt_application,
    tmp_path: Path,
) -> None:
    """A READY while another label is current still answers this label's frame.

    Both labels observe the same source, so they share one encode. Switching to
    the second label must not detach the first one's READY listener: the
    inactive label re-answers its own current demand, and neither label needs a
    seek, a policy change or a re-import.
    """

    from threading import Event

    started = Event()
    release = Event()
    media_path = _write_nonstandard_uhd_fixture(
        tmp_path / "screen-recording-3840x2088.mp4"
    )
    first_project = _project(tmp_path, media_path, asset_id="asset-uhd")
    # Same directory, so the Project's media locator still resolves to the same
    # file: this case is about one shared source observed by two labels.
    second_project = tmp_path / "asset-uhd-copy.movix"
    second_project.write_bytes(first_project.read_bytes())
    window = None
    try:
        window, driver = _open_workspace(
            qt_application,
            first_project,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="the shared proxy generation to start",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        first_tab_id = _current_scope(window)
        first_runtime = window._tabs_by_id[first_tab_id]
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("original",),
            description="the first label's original-media picture",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )

        assert window.open_project(second_project) is not None
        driver.wait_for(
            lambda: len(window.workspace.observe().tabs) == 2,
            description="the second label to open",
        )
        assert _current_scope(window) != first_tab_id
        release.set()
        driver.wait_for(
            lambda: _row(window, "asset-uhd").status_token == "proxy_ready",
            description="the shared proxy to become ready",
            observe=lambda: _row(window, "asset-uhd").status_text,
            timeout_ms=120_000,
        )
        # The current label takes its picture, and so does the inactive one:
        # each label answers its own demand from its own runtime.
        driver.wait_for(
            lambda: _preview_frame_sources(window) == ("proxy",),
            description="the current label's proxy picture",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        driver.wait_for(
            lambda: _runtime_frame_sources(first_runtime) == ("proxy",),
            description="the inactive label's proxy picture",
            observe=lambda: _runtime_frame_sources(first_runtime),
            timeout_ms=60_000,
        )
        assert window.workspace.proxy_generation_scheduler.diagnostics()[
            "completed"
        ] == 1
    finally:
        release.set()
        if window is not None:
            try:
                window.close()
            finally:
                qt_application.processEvents()


def test_interleaved_ready_of_two_contributions_does_not_resubmit(
    qt_application,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """A→B→A→B READY of one demand issues one refresh per contribution.

    The guard belongs to the *current demand* and records one entry per
    contributing Asset (its last published proxy revision). With a single shared
    slot the alternating notifications of two layers would each look new, and
    the in-flight refresh (parked at the decode port here) would be cancelled
    and restarted on every notification.
    """

    from dataclasses import replace
    from threading import Event

    from movix.app import ProxyGenerationRequest
    from movix.app.proxy_policy import ProxyTriggerReason

    started = Event()
    release = Event()
    media_a = _write_nonstandard_uhd_fixture(tmp_path / "a-3840x2088.mp4")
    media_b = _write_nonstandard_uhd_fixture(tmp_path / "b-3840x2088.mp4")
    project_path = _two_clip_project(
        tmp_path,
        (("asset-a", media_a), ("asset-b", media_b)),
        overlapping=True,
    )
    window = None
    window_closed = False
    try:
        window, driver = _open_workspace(
            qt_application,
            project_path,
            encoder=_gated_encoder(started, release),
        )
        driver.wait_for(
            started.is_set,
            description="the proxy generation to start",
            observe=lambda: _row(window, "asset-a").status_text,
            timeout_ms=120_000,
        )
        driver.wait_for(
            lambda: set(_preview_frame_assets(window))
            == {"asset-a", "asset-b"},
            description="a demand carrying both contributions",
            observe=lambda: _preview_frame_assets(window),
            timeout_ms=60_000,
        )
        driver.wait_for(
            lambda: set(_preview_frame_sources(window)) == {"original"},
            description="both layers decoded from their original media",
            observe=lambda: _preview_frame_sources(window),
            timeout_ms=60_000,
        )
        adapter = window._current_runtime().preview_runtime._video_decoder
        submitted: list = []

        def parked(request):
            submitted.append(request)

        monkeypatch.setattr(adapter, "request_refreshed", parked)
        scope = _current_scope(window)
        policy = window.workspace.proxy_policy
        contexts = {
            asset_id: _context(media_path, scope, asset_id=asset_id)
            for asset_id, media_path in (
                ("asset-a", media_a),
                ("asset-b", media_b),
            )
        }
        before = _project_state(window)
        release.set()
        driver.wait_for(
            lambda: len(submitted) == 2,
            description="one refresh per finished contribution",
            observe=lambda: len(submitted),
            timeout_ms=120_000,
        )

        # A→B→A→B READY of the same two verified artefacts, delivered one at a
        # time so the interleaving really passes through the guard.
        for asset_id in ("asset-a", "asset-b", "asset-a", "asset-b"):
            policy.request_for(
                contexts[asset_id],
                reason=ProxyTriggerReason.USER_FORCE,
            )
            _deliver_queued_notifications(qt_application)
        driver.process_events()
        assert len(submitted) == 2

        # A different proxy revision of a contribution is real new work.
        scheduler = window.workspace.proxy_generation_scheduler
        alternate = replace(
            contexts["asset-a"].spec_plan().spec,
            gop_frames=1,
        )
        scheduler.request(
            ProxyGenerationRequest(
                scope=scope,
                asset_id="asset-a",
                original_path=media_a,
                media_revision=contexts["asset-a"].media_revision,
                spec=alternate,
                trigger=ProxyTriggerReason.USER_FORCE.value,
            )
        )
        driver.wait_for(
            lambda: len(submitted) == 3,
            description="a new proxy revision to re-answer the demand",
            observe=lambda: len(submitted),
            timeout_ms=120_000,
        )

        # The record belongs to this demand; closing the label drops it too.
        preview_runtime = window._current_runtime().preview_runtime
        assert preview_runtime._proxy_refresh_demand is not None
        driver.preview().click_next_frame()
        driver.wait_for(
            lambda: preview_runtime._proxy_refresh_demand is None,
            description="the guard record to be released by the new demand",
            observe=lambda: (
                preview_runtime._proxy_refresh_demand,
                preview_runtime._proxy_refresh_issued,
            ),
        )
        assert preview_runtime._proxy_refresh_issued == {}
        assert _project_state(window) == before

        assert window.close_current() is True
        driver.process_events()
        assert preview_runtime._proxy_refresh_demand is None
        assert preview_runtime._proxy_refresh_issued == {}
        window_closed = True
    finally:
        release.set()
        if window is not None and not window_closed:
            _close(window, qt_application)
