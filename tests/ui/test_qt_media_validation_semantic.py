"""Provisional media through the real Workspace: editable, preview, verified.

This is the product loop of the "quick import + background full verification"
pipeline: a provisional Asset may be placed and edited on the Timeline, and the
formal Preview replays it from real on-demand frames under an explicit
"Verifying media" notice while the background verification is still running.
The same running tab then publishes the verified evidence. A verification that
fails stays typed and keeps the user's edits.
"""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6 and the native media module are required",
)

_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
_MEDIA = _FIXTURES / "preview_25fps.mp4"
_TIMEOUT_SECONDS = 60.0
_GATE_CODES = {"media_validation_pending", "media_validation_failed"}


def _provisional_project(
    path: Path,
    *,
    media: Path,
    target_media: Path | None = None,
    edit_rate: object | None = None,
    source_seconds: object | None = None,
    clear_declared_rate: bool = False,
) -> Path:
    from movix.core import (
        Asset,
        ConformPolicy,
        FrameRate,
        MediaPathFlavor,
        MediaValidationRecord,
        ProjectDocumentContext,
        Time,
        TimeRange,
        TrackKind,
        create_project_semantic_snapshot,
    )
    from movix.core._project_codec import project_to_bytes
    from movix.media import (
        CadenceProbeMode,
        import_probed_asset,
        local_media_target,
        probe_local_media,
    )

    from tests.core.support import insert_media_clip, make_empty_project

    quick = probe_local_media(media, cadence_probe_mode=CadenceProbeMode.NONE)
    project = make_empty_project(
        name="Provisional media",
        project_id="project-provisional-media",
        edit_rate=edit_rate or FrameRate(25, 1),
    )
    asset = import_probed_asset(
        project,
        quick,
        asset_id="asset-provisional",
        name="Provisional",
        semantic_media_target=local_media_target(target_media or media),
    )
    if clear_declared_rate:
        # A container without any header rate candidate: placement could only
        # admit the Clip in unknown-cadence (Time) semantics.
        project._replace_asset(
            asset_id="asset-provisional",
            replacement=Asset(
                id=asset.id,
                name=asset.name,
                semantic_media_target=asset.semantic_media_target,
                streams=asset.streams,
                expected_media_baseline=asset.expected_media_baseline,
                confirmed_stream_ids=asset.confirmed_stream_ids,
                metadata=asset.metadata,
                validation=MediaValidationRecord.pending(None),
            ),
        )
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-v1", name="V1", kind=TrackKind.MEDIA)
    insert_media_clip(
        editor,
        project,
        track_id="track-v1",
        clip_id="clip-provisional",
        asset_id="asset-provisional",
        stream_id="video-stream-0",
        at=Time.zero(),
        source_range=(
            TimeRange(Time.zero(), Time.seconds(1))
            if source_seconds is None
            else source_seconds
        ),
        conform=ConformPolicy.NONE,
    )
    create_project_semantic_snapshot(project)
    target = path / "provisional.movix"
    target.write_bytes(
        project_to_bytes(
            project,
            target_context=ProjectDocumentContext(
                MediaPathFlavor.WINDOWS,
                str(target).replace("\\", "/"),
            ),
        )
    )
    return target


def _wait_for(application, predicate, timeout: float = _TIMEOUT_SECONDS) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        application.processEvents()
        if predicate():
            return True
        time.sleep(0.02)
    return False


def _preview_gate_code(runtime) -> str | None:
    state = runtime.preview_panel.av_state
    if state is None or state.error is None:
        return None
    return state.error.code


def _open(window, application):
    from tests.ui.support import WorkspaceDriver

    window.resize(1_600, 900)
    window.show()
    application.processEvents()
    return WorkspaceDriver(window, application=application)


def test_provisional_media_verifies_and_unblocks_the_running_tab(
    qt_application,
    tmp_path: Path,
) -> None:
    from movix.core import MediaValidationState, Time
    from movix.ui.qt import WorkspaceWindow

    project_path = _provisional_project(tmp_path, media=_MEDIA)
    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    driver = _open(window, qt_application)
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    runtime = window._tabs_by_id[tab.tab_id]

    # The same running tab publishes the full evidence through its own
    # ProjectSession; the provisional Clip is never dropped or retimed.
    assert _wait_for(
        qt_application,
        lambda: session.observe()
        .project.get_asset("asset-provisional")
        .validation.state
        is MediaValidationState.FULL_SCAN_READY,
    )
    assert _wait_for(
        qt_application,
        lambda: _preview_gate_code(runtime) not in _GATE_CODES,
    )
    project = session.observe().project
    asset = project.get_asset("asset-provisional")
    assert asset.streams[0].frame_rate is not None
    clip = project.timeline.tracks[0].items[0]
    assert clip.timeline_range.start == Time.zero()
    assert clip.timeline_range.duration == Time.seconds(1)
    assert window.workspace.observe().tabs[0].project_revision >= 1
    # Timeline frame loading works from the quick facts alone: the filmstrip
    # samples the provisional Asset without waiting for the full scan.
    assert _wait_for(
        qt_application,
        lambda: bool(
            getattr(
                runtime.timeline_resource_runtime,
                "_filmstrip_images",
                {},
            )
        ),
    )
    driver.close_tab_with_discard(0)


def test_failed_verification_keeps_the_edit_and_stays_typed(
    qt_application,
    tmp_path: Path,
) -> None:
    from movix.core import MediaValidationState
    from movix.ui.qt import WorkspaceWindow

    missing = tmp_path / "missing-camera.mp4"
    project_path = _provisional_project(
        tmp_path, media=_MEDIA, target_media=missing
    )

    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    driver = _open(window, qt_application)
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    runtime = window._tabs_by_id[tab.tab_id]

    assert _wait_for(
        qt_application,
        lambda: session.observe()
        .project.get_asset("asset-provisional")
        .validation.state
        is MediaValidationState.FULL_SCAN_FAILED,
    )
    # The same missing file also fails the consumer's own fresh observation, so
    # the canonical first issue may be the concrete media failure; either way the
    # media is blocked with a typed reason instead of being consumed silently.
    assert _wait_for(
        qt_application,
        lambda: _preview_gate_code(runtime)
        in {"media_validation_failed", "media_missing"},
    )
    project = session.observe().project
    assert project.get_asset("asset-provisional").validation.failure is not None
    assert len(project.timeline.tracks[0].items) == 1
    driver.close_tab_with_discard(0)


def test_incompatible_full_facts_surface_a_typed_failure(
    qt_application,
    tmp_path: Path,
) -> None:
    from movix.core import FrameRate, MediaValidationFailure, MediaValidationState, Time, TimeRange
    from movix.ui.qt import WorkspaceWindow

    project_path = _provisional_project(
        tmp_path,
        media=_MEDIA,
        edit_rate=FrameRate(30, 1),
        source_seconds=TimeRange(Time.zero(), Time(4, 30)),
        clear_declared_rate=True,
    )
    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    driver = _open(window, qt_application)
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )
    runtime = window._tabs_by_id[tab.tab_id]

    assert _wait_for(
        qt_application,
        lambda: session.observe()
        .project.get_asset("asset-provisional")
        .validation.state
        is MediaValidationState.FULL_SCAN_FAILED,
    )
    asset = session.observe().project.get_asset("asset-provisional")
    assert asset.validation.failure is (
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS
    )
    # Nothing was partially published and the user's edit survives.
    assert all(stream.frame_rate is None for stream in asset.streams)
    project = session.observe().project
    assert len(project.timeline.tracks[0].items) == 1
    assert project.timeline.tracks[0].items[0].timeline_range.duration == Time(4, 30)
    # Preview and the Media Panel both show the failure instead of staying
    # silently pending or claiming verified media.
    assert _wait_for(
        qt_application,
        lambda: _preview_gate_code(runtime) == "media_validation_failed",
    )
    panel_runtime = runtime.media_panel_runtime
    assert panel_runtime is not None
    assert _wait_for(
        qt_application,
        lambda: any(
            row.status_token == "media_validation_failed"
            for row in panel_runtime.panel.projections
        ),
    )
    driver.close_tab_with_discard(0)


def test_rejected_publish_never_stays_silently_pending(
    monkeypatch,
    qt_application,
    tmp_path: Path,
) -> None:
    """A commit-time rejection publishes the typed failure, never silence."""

    from movix.core import MediaValidationFailure, MediaValidationState
    from movix.ui.qt import product_shell as shell_module
    from movix.ui.qt import WorkspaceWindow

    real_apply = shell_module.apply_media_validation_update
    calls = {"count": 0}

    def racing_apply(session, update):
        if calls["count"] == 0 and update.streams is not None:
            calls["count"] += 1
            # Simulate another edit landing between the decision and the
            # commit, so Core rejects the verified candidate.
            raise RuntimeError("simulated candidate rejection")
        return real_apply(session, update)

    monkeypatch.setattr(shell_module, "apply_media_validation_update", racing_apply)
    monkeypatch.setattr(
        shell_module,
        "media_validation_candidate_is_admissible",
        lambda project, update: False,
    )

    project_path = _provisional_project(tmp_path, media=_MEDIA)
    window = WorkspaceWindow()
    assert window.open_project(project_path) is not None
    driver = _open(window, qt_application)
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    session = window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )

    assert _wait_for(
        qt_application,
        lambda: session.observe()
        .project.get_asset("asset-provisional")
        .validation.state
        is MediaValidationState.FULL_SCAN_FAILED,
    )
    asset = session.observe().project.get_asset("asset-provisional")
    assert asset.validation.failure is (
        MediaValidationFailure.VALIDATION_INCOMPATIBLE_WITH_EDITS
    )
    assert all(stream.frame_rate is None for stream in asset.streams)
    driver.close_tab_with_discard(0)


def test_provisional_media_previews_before_full_verification(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Preview shows real provisional frames instead of waiting ~full scan."""

    from threading import Event

    import movix.media.observation_owner as owner_module
    from movix.core import MediaValidationState
    from movix.media import CadenceProbeMode
    from movix.ui.qt import WorkspaceWindow

    real = owner_module.observe_media_target
    started = Event()
    release = Event()

    def blocking(asset_id, target, *, location, **kwargs):
        if kwargs.get("cadence_probe_mode") is CadenceProbeMode.FULL_SCAN:
            started.set()
            cancel_event = kwargs.get("cancel_event")
            while not release.is_set() and not (
                cancel_event is not None and cancel_event.is_set()
            ):
                release.wait(0.01)
        return real(
            asset_id,
            target,
            location=location,
            cadence_probe_mode=kwargs["cadence_probe_mode"],
            cancel_event=kwargs["cancel_event"],
        )

    monkeypatch.setattr(owner_module, "observe_media_target", blocking)
    project_path = _provisional_project(tmp_path, media=_MEDIA)
    window = WorkspaceWindow()
    try:
        assert window.open_project(project_path) is not None
        driver = _open(window, qt_application)
        state = window.workspace.observe()
        tab = next(tab for tab in state.tabs if tab.is_current)
        session = window.workspace.get_project_session(
            tab_id=tab.tab_id, session_id=tab.session_id
        )
        runtime = window._tabs_by_id[tab.tab_id]
        # The background verification is genuinely still running.
        assert started.wait(30.0)
        assert (
            session.observe()
            .project.get_asset("asset-provisional")
            .validation.state
            is MediaValidationState.FULL_SCAN_PENDING
        )
        # The input color is a separate, pre-existing user decision: confirm
        # it through the real Color controls, then the only remaining gate is
        # the full-scan evidence this test deliberately keeps pending.
        preview = driver.preview()
        if preview.error_code() == "color_confirmation_required":
            driver.timeline().select_clip("clip-provisional")
            driver.wait_for(
                lambda: preview.color_projection() is not None,
                description="Color inspector to bind the provisional Clip",
            )
            preview.click_color_control("movix-color-check-input")
            driver.wait_for(
                preview.color_confirm_enabled,
                description="input color confirmation to be offered",
            )
            preview.click_color_control("movix-color-confirm-input")
        # Preview is not blocked: it decodes real frames from the confirmed
        # binding at the requested presentation time.
        assert _wait_for(
            qt_application,
            lambda: runtime.preview_panel.av_state is not None
            and runtime.preview_panel.av_state.error is None
            and runtime.preview_panel.av_state.visual_status.value == "frame",
        )
        assert runtime.preview_panel._preview_status_label.text() == (
            "Verifying media"
        )

        release.set()
        assert _wait_for(
            qt_application,
            lambda: session.observe()
            .project.get_asset("asset-provisional")
            .validation.state
            is MediaValidationState.FULL_SCAN_READY,
        )
        # Once every admitted Asset is verified the notice clears itself.
        assert _wait_for(
            qt_application,
            lambda: runtime.preview_panel._preview_status_label.text()
            == "Frame",
        )
        driver.close_tab_with_discard(0)
    finally:
        release.set()
