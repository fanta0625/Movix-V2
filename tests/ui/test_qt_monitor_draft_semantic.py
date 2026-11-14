"""The session-only monitor draft follows the real Workspace lifecycle.

Owner: ``movix.ui.qt``. These tests drive the formal Workspace controls and
assert the accepted Program frame plus the one live monitor draft held by the
per-tab preview coordinator:

* switching the edited Clip, switching project tabs and locking the Track all
  end the draft and restore the accepted frame with zero history;
* an audio level slider gesture publishes and reclaims the monitor level draft
  around its own single commit boundary.

Offscreen passing is regression evidence only, not physical GUI/DPI or device
audio acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import os
from pathlib import Path
import shutil

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview",
)

from movix.app import (  # noqa: E402
    MonitorAudioLevelDraft,
    MonitorVideoParameterDraft,
)
from movix.core import FrameRate, Time, TimeRange  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _CENTER,
    _derived_project,
    _LEFT,
    _OPACITY_SLIDER,
    _SAMPLE_TIME,
    _SCALE_SLIDER,
    _samples,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_OVERLAY_CLIP = "clip-overlay"
_BASE_CLIP = "clip-base"
_AUDIO_TRACK_SLIDER = "audioMixTrackLevelSlider"


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path):
    window.resize(1_920, 1_080)
    assert window.open_project(project) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    preview.use_canonical_preview_raster()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered Timeline tracks to appear",
    )
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1):
        timeline.root._propose_horizontal_scale(Fraction(1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1),
            description="1x Timeline horizontal scale",
        )
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame",
        timeout_ms=30_000,
    )
    timeline.select_clip(_OVERLAY_CLIP)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame for the selected Clip",
    )
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: _samples(preview, (_CENTER,)) is not None
        and preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME,
        description="accepted Program frame at the sample time",
        timeout_ms=30_000,
    )
    return preview, timeline


def _coordinator(window: WorkspaceWindow):
    return window._current_runtime().preview_runtime._coordinator


def _session(window: WorkspaceWindow):
    runtime = window._current_runtime()
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id,
    )


def test_switching_the_clip_discards_the_parameter_draft(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="switch-clip.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CENTER, _LEFT)
    try:
        preview, timeline = _open(window, driver, project)
        session = _session(window)
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("video")
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.3)
        driver.wait_for(
            lambda: _samples(preview, points) not in (None, accepted),
            description="the drafted opacity to reach the Program frame",
            timeout_ms=30_000,
        )
        coordinator = _coordinator(window)
        draft = coordinator._monitor_draft
        assert isinstance(draft, MonitorVideoParameterDraft)
        assert draft.clip_id == _OVERLAY_CLIP
        assert draft.opacity is not None and draft.opacity < Fraction(1)

        # Selecting another Clip ends the draft: the accepted frame returns and
        # nothing was committed.
        timeline.select_clip(_BASE_CLIP)
        driver.wait_for(
            lambda: _samples(preview, points) == accepted,
            description="the accepted Program frame after the target changed",
            timeout_ms=30_000,
        )
        assert coordinator._monitor_draft is None
        after = session.observe()
        assert after.project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity == Fraction(1)
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)


def test_switching_tabs_discards_the_parameter_draft(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="switch-tab.movix.json")
    second = tmp_path / "switch-tab-second.movix.json"
    shutil.copy2(project, second)
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CENTER,)
    try:
        preview, _timeline = _open(window, driver, project)
        runtime = window._current_runtime()
        session = _session(window)
        before = session.observe()
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("video")
        driver.press_slider(_SCALE_SLIDER)
        driver.move_slider(_SCALE_SLIDER, fraction=0.2)
        driver.wait_for(
            lambda: _samples(preview, points) not in (None, accepted),
            description="the drafted scale to reach the Program frame",
            timeout_ms=30_000,
        )
        assert runtime.preview_runtime._coordinator._monitor_draft is not None

        assert window.open_project(second) is not None
        driver.process_events()
        current = window._current_runtime()
        assert current is not runtime
        # The first tab's runtime was told to drop its draft when it lost focus.
        assert runtime.preview_runtime._coordinator._monitor_draft is None

        driver.select_tab(0)
        driver.wait_for(
            lambda: window._current_runtime() is runtime,
            description="the first project tab to become current again",
        )
        driver.wait_for(
            lambda: _samples(preview, points) == accepted,
            description="the accepted Program frame after the tab switch",
            timeout_ms=30_000,
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)


def test_locked_track_offers_no_draft_gesture(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="locked-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview, timeline = _open(window, driver, project)
        session = _session(window)
        driver.open_inspector_page("video")
        # The video band displays the canonical layer order, so address the
        # Track that owns the drafted overlay Clip by identity instead of a
        # display lane number.
        timeline.toggle_track_lock(timeline.track_index("v2"))
        driver.wait_for(
            lambda: not driver.slider(_OPACITY_SLIDER).isEnabled(),
            description="the locked Track to disable the opacity slider",
        )
        before = session.observe()
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.3)
        driver.process_events()
        assert _coordinator(window)._monitor_draft is None
        after = session.observe()
        assert after.project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity == Fraction(1)
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert preview.composition_frame_visible() is True
    finally:
        _dispose_window(window, qt_application)


def _real_audio_project(directory: Path) -> Path:
    """Build one real-media audio-only Project with an admitted baseline.

    A Preview coordinator only exists once the Program is admitted from real
    media, so the level draft has to be driven against a project whose audio is
    physically observable.
    """

    from movix.core import (
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        Project,
        ProgramCanvas,
        ProgramSettings,
        TimeRange,
        TrackKind,
    )
    from movix.core._clip import Clip
    from movix.media import (
        CadenceProbeMode,
        adapt_probe_to_expected_media_baseline,
        import_probed_asset,
        media_file_identity,
        probe_local_media,
    )
    from tests.ui.support.composite import audio_element
    from tests.ui.test_qt_monitor_draft_pixels import _FIXTURES

    media = directory / "av_sync_preview.mp4"
    shutil.copy2(_FIXTURES / "av_sync_preview.mp4", media)
    stat = media.stat()
    probe = probe_local_media(
        media, cadence_probe_mode=CadenceProbeMode.FULL_SCAN
    )
    flavor = (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )
    project = Project.create(
        name="Monitor level draft",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1), ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
        project_id="project-monitor-level-draft",
        sequence_id="sequence-1",
        timeline_id="timeline-1",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id="asset-monitor-level-draft",
        name="Level draft media",
        semantic_media_target=LocalSemanticMediaTarget(
            flavor, str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={1: "audio-monitor-level-draft"},
        confirmed_stream_ids=("audio-monitor-level-draft",),
    )
    stream = asset.get_stream("audio-monitor-level-draft")
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(track_id="track-a1", name="A1", kind=TrackKind.MEDIA)
    editor.insert_clip(
        "track-a1",
        Clip(
            id="clip-audio-draft",
            name="Voice",
            timeline_range=TimeRange(Time.zero(), Time.seconds(4)),
            elements=(
                audio_element(
                    "element-audio-draft",
                    asset.id,
                    stream.id,
                    duration=Time.seconds(4),
                ),
            ),
            primary_element_id="element-audio-draft",
        ),
    )
    target = directory / "audio-level-draft.movix"
    project.save_json(target)
    return target


def test_audio_level_slider_publishes_and_reclaims_the_monitor_draft(
    qt_application, tmp_path: Path,
) -> None:
    project = _real_audio_project(tmp_path)
    window = WorkspaceWindow()
    try:
        assert window.open_project(project) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        driver.open_audio_mix()
        session = _session(window)
        before = session.observe()
        coordinator = _coordinator(window)
        assert session.observe().editing.history.entry_count == 0

        driver.press_slider(_AUDIO_TRACK_SLIDER)
        driver.move_slider(_AUDIO_TRACK_SLIDER, fraction=0.5)
        driver.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the level gesture to publish the monitor draft",
        )
        draft = coordinator._monitor_draft
        assert isinstance(draft, MonitorAudioLevelDraft)
        assert draft.track_id == "track-a1"
        assert draft.level_adjustment_db < 0
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db == Fraction(0)

        driver.escape_slider_drag(_AUDIO_TRACK_SLIDER)
        driver.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="Escape to reclaim the monitor level draft",
        )
        assert session.observe().editing.history.entry_count == 0

        driver.press_slider(_AUDIO_TRACK_SLIDER)
        driver.move_slider(_AUDIO_TRACK_SLIDER, fraction=0.5)
        driver.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the second level gesture to publish the draft",
        )
        driver.release_slider(_AUDIO_TRACK_SLIDER, fraction=0.5)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="the level release to commit exactly one entry",
        )
        driver.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the accepted level to reclaim the monitor draft",
        )
        assert session.observe().project.timeline.get_track(
            "track-a1"
        ).audio_level_db < 0
    finally:
        _dispose_window(window, qt_application)


def test_audio_fade_slider_publishes_and_reclaims_the_monitor_draft(
    qt_application, tmp_path: Path,
) -> None:
    from movix.app import MonitorAudioFadeDraft

    project = _real_audio_project(tmp_path)
    window = WorkspaceWindow()
    try:
        assert window.open_project(project) is not None
        window.resize(1_920, 1_080)
        window.show()
        qt_application.processEvents()
        driver = WorkspaceDriver(window, application=qt_application)
        driver.open_audio_mix()
        session = _session(window)
        before = session.observe()
        coordinator = _coordinator(window)
        assert session.observe().editing.history.entry_count == 0

        driver.press_slider("audioFadeInSlider")
        driver.move_slider("audioFadeInSlider", fraction=0.5)
        driver.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the fade gesture to publish the monitor draft",
        )
        draft = coordinator._monitor_draft
        assert isinstance(draft, MonitorAudioFadeDraft)
        assert draft.clip_id == "clip-audio-draft"
        assert draft.fade is not None and draft.fade.fade_in > Time.zero()
        assert draft.clip_range == TimeRange(Time.zero(), Time.seconds(4))
        # A draft is never Project content or history.
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().project.timeline.get_clip(
            "clip-audio-draft"
        ).audio_fade is None

        # Escape reclaims the draft and restores the accepted fields.
        driver.escape_slider_drag("audioFadeInSlider")
        driver.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="Escape to reclaim the monitor fade draft",
        )
        assert session.observe().editing.history.entry_count == 0
        assert session.observe().project.timeline.get_clip(
            "clip-audio-draft"
        ).audio_fade is None

        # A release is the single commit boundary.
        driver.press_slider("audioFadeInSlider")
        driver.move_slider("audioFadeInSlider", fraction=0.5)
        driver.wait_for(
            lambda: coordinator._monitor_draft is not None,
            description="the second fade gesture to publish the draft",
        )
        driver.release_slider("audioFadeInSlider", fraction=0.5)
        driver.wait_for(
            lambda: session.observe().editing.history.entry_count
            == before.editing.history.entry_count + 1,
            description="the fade release to commit exactly one entry",
        )
        clip = session.observe().project.timeline.get_clip(
            "clip-audio-draft"
        )
        assert clip.audio_fade is not None
        assert clip.audio_fade.fade_in > Time.zero()
        driver.wait_for(
            lambda: coordinator._monitor_draft is None,
            description="the accepted fade to reclaim the monitor draft",
        )
    finally:
        _dispose_window(window, qt_application)


def test_closing_the_tab_discards_the_draft_and_reopen_sees_accepted(
    qt_application, tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="close-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    points = (_CENTER,)
    try:
        preview, _timeline = _open(window, driver, project)
        accepted = _samples(preview, points)
        assert accepted is not None
        driver.open_inspector_page("video")
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.3)
        driver.wait_for(
            lambda: _samples(preview, points) not in (None, accepted),
            description="the drafted opacity to reach the Program frame",
            timeout_ms=30_000,
        )
        # A draft is not a Project change, so the tab is clean and closes
        # without any confirmation; the draft dies with the session.
        driver.close_tab(0)
        driver.wait_for(
            lambda: window._current_runtime() is None,
            description="the drafted tab to close",
        )
        # Reopening reads the accepted Project: the uncommitted value was never
        # stored anywhere.
        preview, _timeline = _open(window, driver, project)
        session = _session(window)
        assert session.observe().project.timeline.get_clip(
            _OVERLAY_CLIP
        ).compositing.opacity == Fraction(1)
        assert session.observe().editing.history.entry_count == 0
        assert _samples(preview, points) == accepted
    finally:
        _dispose_window(window, qt_application)
