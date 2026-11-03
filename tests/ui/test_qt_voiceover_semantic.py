"""Real Workspace voiceover recording semantics (``AUD-UC-002``).

Drives the formal Audio library entry, the real recording panel controls and
the real Router/``ProjectSession`` transaction. A fake capture port and a fake
audition sink stand in for the microphone and speakers; injected PCM proves the
lifecycle, Project and cleanup wiring only and is **not** physical capture,
device or sound evidence.
"""

from __future__ import annotations

import importlib.util
import math
import struct
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec("PySide6") is None,
    reason="PySide6 is not installed",
)

from movix.app.voiceover import (  # noqa: E402
    VoiceoverDevice,
    VoiceoverFormat,
    VoiceoverOwner,
    VoiceoverPhase,
    VoiceoverRecorder,
    VoiceoverRecordingError,
)
from movix.core import (  # noqa: E402
    FrameRate,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TrackKind,
)
from tests.ui.support.semantic import (  # noqa: E402
    VoiceoverDriver,
    WorkspaceDriver,
)
from tests.ui.support.capabilities import require_audio_output_device  # noqa: E402
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_RATE = 48_000
_FIXTURE = (
    Path(__file__).parents[1] / "fixtures" / "media" / "linked_av_project.movix.json"
)


class _FakePort:
    """Production-shaped capture port; tests feed PCM through the recorder."""

    def __init__(self, *, devices: tuple[VoiceoverDevice, ...] | None = None):
        self._devices = devices or (
            VoiceoverDevice("mic-1", "Test Microphone"),
            VoiceoverDevice("mic-2", "Second Microphone"),
        )
        self.open_error: BaseException | None = None
        self.opened: list[str] = []
        self.closed = 0

    def devices(self) -> tuple[VoiceoverDevice, ...]:
        return self._devices

    def open(self, device_key: str, capture_id: int) -> VoiceoverFormat:
        if self.open_error is not None:
            raise self.open_error
        self.opened.append(device_key)
        return VoiceoverFormat(_RATE, 1)

    def close(self) -> None:
        self.closed += 1


class _AuditionSignals:
    """Signal owner for the audition double (kept alive by the double)."""

    def __init__(self) -> None:
        from PySide6.QtCore import QObject, Signal

        class _Signals(QObject):
            finished = Signal()
            failed = Signal(str, str)

        self.node = _Signals()
        self.finished = self.node.finished
        self.failed = self.node.failed


class _FakeAudition:
    """Audition port double: records what the panel asked it to play."""

    def __init__(self) -> None:
        self._signals = _AuditionSignals()
        self.finished = self._signals.finished
        self.failed = self._signals.failed
        self.playing = False
        self.started: list[object] = []

    def start(self, audio_format: object, reader: object) -> None:
        self.started.append((audio_format, reader))
        self.playing = True

    def stop(self) -> None:
        self.playing = False

    def finish(self) -> None:
        """Simulate the end of the audition through the real signal path."""

        self.finished.emit()


def _pcm(frames: int, *, frequency: int = 440) -> bytes:
    return b"".join(
        struct.pack(
            "<h",
            int(3_000 * math.sin(2 * math.pi * frequency * i / _RATE)),
        )
        for i in range(frames)
    )


def _project(path: Path, *, with_track: bool) -> Path:
    project = Project.create(
        name="Voiceover Workspace",
        sequence_name="Main",
        timeline_name="Timeline",
        program_settings=ProgramSettings(
            edit_rate=FrameRate(25, 1),
            canvas=ProgramCanvas(1_920, 1_080, Fraction(1, 1)),
        ),
    )
    if with_track:
        editor = project.edit_timeline(project.timeline.id)
        editor.add_track(name="A1", kind=TrackKind.MEDIA, track_id="track-voice")
    project.save_json(str(path))
    return path


def _window(
    qt_application,
    tmp_path: Path,
    *,
    with_track: bool = False,
    fixture: Path | None = None,
):
    from movix.ui.qt import WorkspaceWindow

    port = _FakePort()
    recorder = VoiceoverRecorder(tmp_path / "recordings", port)
    auditions: list[_FakeAudition] = []

    def _factory(_parent):
        audition = _FakeAudition()
        auditions.append(audition)
        return audition

    window = WorkspaceWindow(
        _voiceover_recorder=recorder,
        _voiceover_audition_factory=_factory,
    )
    workspace_driver = WorkspaceDriver(window, application=qt_application)
    project = (
        fixture
        if fixture is not None
        else _project(tmp_path / "voiceover.movix", with_track=with_track)
    )
    assert window.open_project(project) is not None
    window.resize(1_920, 1_080)
    window.show()
    workspace_driver.process_events()
    driver = VoiceoverDriver(window, application=qt_application)
    driver.open_panel()
    return window, recorder, port, auditions, driver, workspace_driver


def _session(window):
    tab = next(item for item in window.workspace.observe().tabs if item.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def _owner(window) -> VoiceoverOwner:
    runtime = window._current_runtime()
    return VoiceoverOwner(runtime.tab_id, runtime.session_id)


def _deliver(recorder: VoiceoverRecorder, frames: int) -> None:
    """Inject PCM for the take the real Start button just opened."""

    capture_id = recorder.active_capture_id()
    assert capture_id is not None
    recorder.append_pcm(capture_id, _pcm(frames))


def _record(driver: VoiceoverDriver, recorder: VoiceoverRecorder, frames: int) -> None:
    driver.click_start()
    assert recorder.active_owner() is not None
    _deliver(recorder, frames)
    driver.click_stop()


def test_recording_panel_full_flow_adds_one_transaction(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, workspace = _window(
        qt_application, tmp_path,
    )
    try:
        assert driver.device_names() == (
            "Test Microphone", "Second Microphone",
        )
        assert driver.status_text() == "No recording yet"
        assert driver.button_states() == {
            "start": True, "stop": False, "audition": False,
            "discard": False, "add": False,
        }

        _record(driver, recorder, _RATE)
        driver.wait_for(
            lambda: "Ready to add" in driver.status_text(),
            description="the finished candidate to be reported",
            observe=driver.status_text,
        )
        candidate = recorder.candidate_for(_owner(window))
        assert candidate is not None
        assert candidate.path.is_file()
        assert driver.button_states()["add"] is True

        # Audition plays through the injected output port and resets on finish.
        driver.click_audition()
        assert auditions[-1].playing is True
        assert auditions[-1].started
        auditions[-1].finish()
        driver.wait_for(
            lambda: auditions[-1].playing is False,
            description="audition to stop at the end of the candidate",
        )
        assert driver.button_states()["audition"] is True

        session = _session(window)
        before = session.observe()
        driver.click_add()
        driver.wait_for(
            lambda: "added to the timeline" in driver.feedback_text(),
            description="the add transaction to be reported",
            observe=driver.feedback_text,
            timeout_ms=30_000,
        )
        after = session.observe()
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count + 1
        )
        assets = after.project.assets
        assert len(assets) == 1
        assert assets[0].name == candidate.path.stem
        tracks = after.project.timeline.tracks
        assert len(tracks) == 1
        assert tracks[0].kind is TrackKind.MEDIA
        assert after.project.sequence.main_media_track_id == tracks[0].id
        clip = tracks[0].items[0]
        assert clip.timeline_range.start == Time.zero()
        assert clip.timeline_range.duration == Time(1, 1)
        assert clip.elements[0].asset_id == assets[0].id
        # The confirmed candidate became Project media and keeps its file.
        assert candidate.path.is_file() is True
        assert recorder.candidate_for(_owner(window)) is None
        assert "No recording yet" in driver.status_text()

        # Undo/Redo through the real Workspace shortcut path.
        workspace.press_undo_shortcut()
        undone = session.observe()
        assert undone.project.assets == ()
        assert undone.project.timeline.tracks == ()
        workspace.press_redo_shortcut()
        assert len(session.observe().project.assets) == 1
    finally:
        _dispose_window(window, qt_application)


def test_discard_and_rerecord_only_touch_the_own_candidate(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, _ = _window(
        qt_application, tmp_path,
    )
    try:
        session = _session(window)
        before = session.observe()
        _record(driver, recorder, 4_800)
        first = recorder.candidate_for(_owner(window))
        assert first is not None
        _record(driver, recorder, 2_400)
        second = recorder.candidate_for(_owner(window))
        assert second is not None and second.path != first.path
        assert first.path.exists() is False
        driver.click_discard()
        driver.wait_for(
            lambda: "No recording yet" in driver.status_text(),
            description="the discarded candidate to disappear",
        )
        assert second.path.exists() is False
        after = session.observe()
        assert after.semantic_snapshot == before.semantic_snapshot
        assert after.editing.history.entry_count == 0
        assert list((tmp_path / "recordings").glob("*.wav")) == []
    finally:
        _dispose_window(window, qt_application)


def test_device_failures_are_reported_and_recoverable(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, _ = _window(
        qt_application, tmp_path,
    )
    try:
        session = _session(window)
        before = session.observe()
        port.open_error = VoiceoverRecordingError(
            "voiceover_capture_unavailable", "device busy",
        )
        driver.click_start()
        driver.wait_for(
            lambda: "could not be opened" in driver.feedback_text(),
            description="the open failure to be reported",
            observe=driver.feedback_text,
        )
        assert driver.button_states()["stop"] is False
        port.open_error = None

        # A device loss mid-capture keeps the captured part as a candidate.
        driver.click_start()
        capture_id = recorder.active_capture_id()
        assert capture_id is not None
        recorder.append_pcm(capture_id, _pcm(9_600))
        recorder.report_failure(
            capture_id, "voiceover_device_lost", "device removed",
        )
        driver.wait_for(
            lambda: "Ready to add" in driver.status_text(),
            description="the truncated candidate to be offered",
            observe=driver.status_text,
        )
        observation = recorder.observe(_owner(window))
        assert observation.truncated is True
        assert observation.error_code == "voiceover_device_lost"
        after = session.observe()
        assert after.semantic_snapshot == before.semantic_snapshot
        assert after.editing.history.entry_count == 0
    finally:
        _dispose_window(window, qt_application)


def test_tab_switch_keeps_the_candidate_and_tab_close_removes_it(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, workspace = _window(
        qt_application, tmp_path,
    )
    try:
        first_runtime = window._current_runtime()
        first_owner = VoiceoverOwner(
            first_runtime.tab_id, first_runtime.session_id,
        )
        _record(driver, recorder, 4_800)
        assert recorder.candidate_for(first_owner) is not None

        # A second Project becomes the current tab while a capture runs: the
        # capture stops and the candidate stays with the tab that recorded it.
        driver.click_start()
        _deliver(recorder, 2_400)
        assert window.open_project(
            _project(tmp_path / "second.movix", with_track=True)
        ) is not None
        workspace.process_events()
        assert window._current_runtime() is not first_runtime
        assert recorder.active_owner() is None
        kept = recorder.candidate_for(first_owner)
        assert kept is not None
        assert kept.path.is_file()
        assert recorder.observe(first_owner).phase is VoiceoverPhase.READY

        # Closing that tab deletes only its own unconfirmed candidate.
        window._tabs.setCurrentIndex(0)
        workspace.process_events()
        assert window._current_runtime() is first_runtime
        assert window.close_current() is True
        for _ in range(20):
            workspace.process_events()
        assert recorder.candidate_for(first_owner) is None
        assert kept.path.exists() is False
    finally:
        _dispose_window(window, qt_application)


def test_workspace_adapter_deliveries_are_bound_to_their_take(
    qt_application, tmp_path: Path,
) -> None:
    """The real port->recorder wiring forwards and verifies the take identity."""

    window, recorder, port, auditions, driver, _ = _window(
        qt_application, tmp_path,
    )
    try:
        session = _session(window)
        # Take A: start, feed one chunk through the Workspace adapter callback.
        driver.click_start()
        first_id = recorder.active_capture_id()
        assert first_id is not None
        window._voiceover_capture_port_pcm(first_id, _pcm(2_400))
        driver.click_stop()
        first = recorder.candidate_for(_owner(window))
        assert first is not None

        # Take B: a fresh identity; a stale delivery of A must change nothing.
        driver.click_start()
        second_id = recorder.active_capture_id()
        assert second_id is not None and second_id != first_id
        window._voiceover_capture_port_pcm(first_id, _pcm(9_600))
        window._voiceover_capture_port_failure(
            first_id, "voiceover_device_lost", "late report for take A",
        )
        running = recorder.observe(_owner(window))
        assert running.phase is VoiceoverPhase.RECORDING
        assert running.capture_id == second_id
        assert running.elapsed == Time.zero()

        window._voiceover_capture_port_pcm(second_id, _pcm(1_200))
        driver.click_stop()
        second = recorder.candidate_for(_owner(window))
        assert second is not None
        assert second.path != first.path
        assert second.duration == Time(1_200, _RATE)
        # A's late failure never published an error for B.
        ready = recorder.observe(_owner(window))
        assert ready.error_code is None
        assert session.observe().project.timeline.tracks == ()
    finally:
        _dispose_window(window, qt_application)


def test_commit_requires_the_revision_the_user_saw(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, _ = _window(
        qt_application, tmp_path,
    )
    try:
        _record(driver, recorder, 4_800)
        runtime = window._current_runtime()
        panel = runtime.voiceover_panel
        candidate = recorder.candidate_for(_owner(window))
        assert candidate is not None
        session = _session(window)
        before = session.observe()
        request = panel._commit_request(candidate)
        assert request is not None
        stale = replace(request, project_revision=request.project_revision + 1)
        window._dispatch_voiceover_commit(runtime, stale)
        driver.wait_for(
            lambda: "Project changed" in driver.feedback_text(),
            description="the stale add intent to be refused",
            observe=driver.feedback_text,
        )
        after = session.observe()
        assert after.semantic_snapshot == before.semantic_snapshot
        assert after.editing.history.entry_count == 0
        assert recorder.candidate_for(_owner(window)) is candidate
        assert candidate.path.is_file() is True
    finally:
        _dispose_window(window, qt_application)


def test_overlapping_second_add_is_rejected_without_side_effects(
    qt_application, tmp_path: Path,
) -> None:
    window, recorder, port, auditions, driver, _ = _window(
        qt_application, tmp_path, with_track=True,
    )
    try:
        session = _session(window)
        driver.select_target(driver.target_index("A1"))
        _record(driver, recorder, _RATE)
        driver.click_add()
        driver.wait_for(
            lambda: "added to the timeline" in driver.feedback_text(),
            description="the first add to commit",
            observe=driver.feedback_text,
            timeout_ms=30_000,
        )
        before = session.observe()
        _record(driver, recorder, _RATE)
        driver.click_add()
        driver.wait_for(
            lambda: "rejected" in driver.feedback_text(),
            description="the overlapping add to be refused",
            observe=driver.feedback_text,
            timeout_ms=30_000,
        )
        after = session.observe()
        assert after.project.assets == before.project.assets
        assert after.semantic_snapshot == before.semantic_snapshot
        assert (
            after.editing.history.entry_count
            == before.editing.history.entry_count
        )
    finally:
        _dispose_window(window, qt_application)


def test_add_uses_the_accepted_playhead_on_an_existing_track(
    qt_application, tmp_path: Path,
) -> None:
    require_audio_output_device()
    window, recorder, port, auditions, driver, workspace = _window(
        qt_application, tmp_path, fixture=_FIXTURE,
    )
    try:
        runtime = window._current_runtime()
        if workspace.preview().error_code() == "media_offline":
            # The committed linked_av_project fixture embeds machine-local
            # absolute media (C:/Users/.../Videos/*.mp4) for its second Media
            # track, so its Program cannot be admitted anywhere else.
            pytest.skip(
                "the committed smoke fixture references machine-local media"
            )
        timeline = workspace.timeline()
        # The fixture is a 30 fps Project; the ruler click lands on that grid.
        timeline.click_ruler(Time(60, 30))
        workspace.wait_for(
            lambda: runtime.render_owner.projection is not None
            and runtime.render_owner.projection._playhead > Time.zero(),
            description="an accepted playhead away from the Project start",
            observe=lambda: (
                None
                if runtime.render_owner.projection is None
                else runtime.render_owner.projection._playhead
            ),
        )
        target = runtime.render_owner.projection._playhead
        assert target.to_fraction() > 1
        driver.open_panel()
        labels = driver.target_labels()
        assert labels[-1] == "New audio track"
        # Both fixture Media Tracks carry content at this playhead, so the
        # default explicit target is a new Track instead of a silent overlap.
        assert driver.target_index("New audio track") == len(labels) - 1
        _record(driver, recorder, _RATE)
        driver.click_add()
        driver.wait_for(
            lambda: "added to the timeline" in driver.feedback_text(),
            description="the playhead add to commit",
            observe=driver.feedback_text,
            timeout_ms=30_000,
        )
        session = _session(window)
        project = session.observe().project
        placed = [
            clip
            for track in project.timeline.tracks
            for clip in track.items
            if clip.elements[0].asset_id == project.assets[-1].id
        ]
        assert len(placed) == 1
        # The insertion point is the accepted playhead floored to the Project
        # edit grid, which is the documented app placement rule.
        from movix.app._frame_time import floor_time_to_frame

        assert placed[0].timeline_range.start == floor_time_to_frame(
            target, project.sequence.program_settings.edit_rate,
        )
    finally:
        _dispose_window(window, qt_application)


def test_zh_cn_catalogue_covers_the_recording_panel(
    qt_application, tmp_path: Path,
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=qt_application, _locale_name="zh_CN"
    )
    window = None
    try:
        window, recorder, port, auditions, driver, _ = _window(
            qt_application, tmp_path,
        )
        from PySide6.QtWidgets import QGroupBox, QPushButton

        panel = driver.find_child(
            QGroupBox, "movix-voiceover-panel", semantic="voiceover panel"
        )
        assert panel.title() == "旁白录制"
        assert driver.find_child(
            QPushButton, "movix-voiceover-start", semantic="start"
        ).text() == "开始录音"
        assert driver.find_child(
            QPushButton, "movix-voiceover-add", semantic="add"
        ).text() == "添加到时间线"
        assert driver.status_text() == "尚未录制"
        assert driver.device_names() == (
            "Test Microphone", "Second Microphone",
        )
    finally:
        if window is not None:
            _dispose_window(window, qt_application)
        owner.close()
