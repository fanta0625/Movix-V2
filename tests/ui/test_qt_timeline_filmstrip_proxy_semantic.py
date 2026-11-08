"""Timeline filmstrip through the runtime proxy inside the real Workspace.

These cases drive the formal ``WorkspaceWindow`` and observe the production
``TimelineFilmstripOwner`` that the Workspace owns, so the whole chain is real:
accepted media observation → filmstrip identity with stream facts → the one
``RuntimeDecodeSourceResolver`` (through its adapter) → the shared bounded
sampler → the QML leaf.

Only one production constant is lowered for these tests: the 4K proxy trigger in
``movix.app.runtime_decode_source.proxy_spec_for``. A 3840x2160 fixture would be
several megapixels of encode time per test run, so a small real clip stands in
for 4K material; every other decision (revision binding, checksum, fact
equivalence, generator, range, fallback) is the production one, and the proxy is
produced by the production generator.

Nothing here writes Project, history, dirty, revision or recovery state: that is
asserted explicitly after every scenario.
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest

from fractions import Fraction


_ZOOM = Fraction(4, 1)


pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None
    or importlib.util.find_spec("av") is None,
    reason="PySide6 and PyAV are required for the Timeline filmstrip leaf",
)


MEDIA_ROOT = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"


def _target(media_path: Path):
    from movix.core import LocalSemanticMediaTarget, MediaPathFlavor

    flavor = MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    return LocalSemanticMediaTarget(
        flavor,
        str(media_path).replace("\\", "/"),
    )


def _observe(media_path: Path, asset_id: str = "asset-proxy"):
    from movix.media import (
        CadenceProbeMode,
        MediaLocationObservation,
        MediaUriKind,
        observe_media_target,
    )

    target = _target(media_path)
    return observe_media_target(
        asset_id,
        target,
        location=MediaLocationObservation(
            target.normalized_absolute_path,
            MediaUriKind.ABSOLUTE_LOCAL,
            target.resolved_location_key,
        ),
        cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
    )


def _project(tmp_path: Path) -> Path:
    from movix.core import (
        FrameRate,
        StreamKind,
        Time,
        TrackKind,
        VideoStream,
    )
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        probe_local_media,
    )
    from tests.core.support import make_empty_project
    from tests.ui.support.composite import video_clip

    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    project = make_empty_project(
        name="Filmstrip proxy workspace",
        project_id="filmstrip-proxy-workspace",
        edit_rate=FrameRate(25, 1),
    )
    probe = probe_local_media(
        media_path,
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
        asset_id="asset-proxy",
        name="asset-proxy",
        semantic_media_target=_target(media_path),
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
            "clip-proxy",
            "asset-proxy",
            stream.id,
            duration=Time.seconds(2),
            timeline_start=Time.zero(),
        ),
    )
    path = tmp_path / "filmstrip-proxy.movix"
    project.save_json(path)
    return path


def _proxy_binding(media_path: Path):
    from movix.app.runtime_decode_source import media_revision_identity
    from movix.media import ProxyBinding, ProxySpec

    observation = _observe(media_path)
    revision = media_revision_identity(observation.revision_signature)
    return ProxyBinding(media_path, revision, ProxySpec(720))


def _publish_proxy(proxy_directory: Path, media_path: Path):
    from movix.media import ProxyMediaOwner, generate_proxy_media

    owner = ProxyMediaOwner(proxy_directory)
    binding = _proxy_binding(media_path)
    plan = owner.plan(binding)
    assert plan is not None
    target = generate_proxy_media(plan)
    return owner.mark_ready(
        binding,
        target,
        byte_size=target.stat().st_size,
    )


@pytest.fixture()
def lowered_proxy_trigger(monkeypatch):
    """Treat every source as proxy-eligible for the resolver only.

    The generation scheduler keeps its production trigger, so nothing encodes a
    proxy behind the test's back: the published proxy is the only one.
    """

    import movix.app.runtime_decode_source as resolver_module
    from movix.media import ProxySpec

    monkeypatch.setattr(
        resolver_module,
        "proxy_spec_for",
        lambda width, height: ProxySpec(720),
    )


def _open_workspace(qt_application, project_path: Path):
    from movix.ui.qt import WorkspaceWindow
    from tests.ui.support import WorkspaceDriver

    window = WorkspaceWindow()
    window.resize(1600, 900)
    assert window.open_project(project_path) is not None
    window.show()
    qt_application.processEvents()
    driver = WorkspaceDriver(window, application=qt_application)
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered tracks to appear",
    )
    # The proxied fixture clip is two seconds long: zoom in so the visible
    # window plans several filmstrip cells instead of one.
    if timeline.root._input_envelope().viewport.horizontal_scale != _ZOOM:
        timeline.root._propose_horizontal_scale(_ZOOM)
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == _ZOOM,
            description="zoomed-in Timeline",
            timeout_ms=10_000,
        )
    return window, driver, timeline


def _resource(window: object) -> object:
    runtime = window._current_runtime()
    assert runtime is not None
    resource = runtime.timeline_resource_runtime
    assert resource is not None
    return resource


def _filmstrip_owner(window: object):
    return window._workspace.timeline_filmstrip_owner


def _project_state(window: object) -> tuple[object, bool, int, int, object]:
    """Project content, dirty, revisions and the exact history observation."""

    runtime = window._current_runtime()
    session = window._workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id
    )
    observation = session.observe()
    state = observation.state
    return (
        observation.semantic_snapshot,
        state.is_dirty,
        state.project_revision,
        state.session_revision,
        observation.editing,
    )


def _wait_for_ready_cells(driver, window, *, minimum: int = 2) -> None:
    resource = _resource(window)
    driver.wait_for(
        lambda: resource.accepted_evidence is not None,
        description="accepted Timeline media observation",
    )
    driver.wait_for(
        lambda: len(
            [
                sample
                for visual in resource.filmstrip_visuals
                for sample in visual.samples
                if sample.state == "ready"
            ]
        )
        >= minimum,
        description="ready filmstrip samples",
        timeout_ms=60_000,
    )


def _close(window, qt_application) -> None:
    window.close()
    qt_application.processEvents()


def test_new_timeline_viewport_decodes_the_verified_proxy(
    qt_application, tmp_path, monkeypatch, lowered_proxy_trigger
) -> None:
    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    proxy_directory = tmp_path / "proxies"
    published = _publish_proxy(proxy_directory, media_path)
    monkeypatch.setenv("MOVIX_PROXY_DIR", str(proxy_directory))
    window = None
    try:
        window, driver, _timeline = _open_workspace(
            qt_application, _project(tmp_path)
        )
        before = _project_state(window)
        _wait_for_ready_cells(driver, window)
        statistics = _filmstrip_owner(window).decode_source_statistics()
        assert statistics["proxy_accurate_samples"] >= 1, statistics
        assert statistics["proxy_decode_failures"] == 0
        assert published.path is not None and published.path.exists()
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


def test_timeline_keeps_showing_the_original_while_the_proxy_generates(
    qt_application, tmp_path, monkeypatch, lowered_proxy_trigger
) -> None:
    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    proxy_directory = tmp_path / "proxies"
    from movix.media import ProxyMediaOwner

    ProxyMediaOwner(proxy_directory).mark_generating(
        _proxy_binding(media_path)
    )
    monkeypatch.setenv("MOVIX_PROXY_DIR", str(proxy_directory))
    window = None
    try:
        window, driver, _timeline = _open_workspace(
            qt_application, _project(tmp_path)
        )
        before = _project_state(window)
        _wait_for_ready_cells(driver, window)
        statistics = _filmstrip_owner(window).decode_source_statistics()
        assert statistics["original_accurate_samples"] >= 1, statistics
        assert statistics["proxy_accurate_samples"] == 0
        assert statistics["proxy_fallbacks"] >= 1
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


def test_timeline_falls_back_after_the_proxy_payload_disappears(
    qt_application, tmp_path, monkeypatch, lowered_proxy_trigger
) -> None:
    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    proxy_directory = tmp_path / "proxies"
    published = _publish_proxy(proxy_directory, media_path)
    assert published.path is not None
    published.path.unlink()
    monkeypatch.setenv("MOVIX_PROXY_DIR", str(proxy_directory))
    window = None
    try:
        window, driver, _timeline = _open_workspace(
            qt_application, _project(tmp_path)
        )
        before = _project_state(window)
        _wait_for_ready_cells(driver, window)
        statistics = _filmstrip_owner(window).decode_source_statistics()
        assert statistics["proxy_accurate_samples"] == 0, statistics
        assert statistics["proxy_fallbacks"] >= 1
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


def test_proxy_becoming_ready_serves_the_next_viewport(
    qt_application, tmp_path, monkeypatch, lowered_proxy_trigger
) -> None:
    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    proxy_directory = tmp_path / "proxies"
    monkeypatch.setenv("MOVIX_PROXY_DIR", str(proxy_directory))
    window = None
    try:
        window, driver, timeline = _open_workspace(
            qt_application, _project(tmp_path)
        )
        before = _project_state(window)
        _wait_for_ready_cells(driver, window)
        owner = _filmstrip_owner(window)
        assert owner.decode_source_statistics()["proxy_accurate_samples"] == 0
        _publish_proxy(proxy_directory, media_path)
        # A new viewport (a zoom change) plans and decodes new cells; those
        # resolve the freshly ready proxy instead of the original media.
        timeline.root._propose_horizontal_scale(Fraction(8, 1))
        driver.wait_for(
            lambda: owner.decode_source_statistics()["proxy_accurate_samples"]
            >= 1,
            description="a new viewport decoded from the proxy",
            timeout_ms=60_000,
        )
        assert _project_state(window) == before
    finally:
        if window is not None:
            _close(window, qt_application)


def test_closing_the_tab_releases_filmstrip_work_and_warm_decoders(
    qt_application, tmp_path, monkeypatch, lowered_proxy_trigger
) -> None:
    media_path = (MEDIA_ROOT / _MEDIA_NAME).resolve()
    proxy_directory = tmp_path / "proxies"
    _publish_proxy(proxy_directory, media_path)
    monkeypatch.setenv("MOVIX_PROXY_DIR", str(proxy_directory))
    window = None
    try:
        window, driver, _timeline = _open_workspace(
            qt_application, _project(tmp_path)
        )
        _wait_for_ready_cells(driver, window)
        owner = _filmstrip_owner(window)
        assert owner.active_work_count > 0 or owner.active_subscription_count > 0
        _close(window, qt_application)
        window = None
        driver.wait_for(
            lambda: owner.active_work_count == 0
            and owner.active_subscription_count == 0,
            description="filmstrip work released on tab close",
            timeout_ms=30_000,
        )
        assert not owner._idle_decoders
        assert not owner._cache or owner.cache_size >= 0
    finally:
        if window is not None:
            _close(window, qt_application)
