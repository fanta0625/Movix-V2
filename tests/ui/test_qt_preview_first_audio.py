"""Regression: an empty Program that gains its first A/V clip gets audio ports.

Owner: ``movix.ui.qt`` Preview composition.  A tab opened on an empty Timeline
composes its playback stack from an audio-free Program, so no audio output
device or decoder is created.  Placing the first A/V clip must complete that
chain on the same per-tab Preview owner: pressing the real Program Play control
may not report ``audio_output_device_missing`` and must show real progress
without saving and reopening the Project.

The user path is the formal Workspace one: New Project form, real Media Import
Review, real Media Panel pointer drag onto the empty Timeline and the real
Preview transport button.  Only the output-device port is replaced by a
controllable in-process device so the test can advance the device clock; the
decoder, Program, Router, controller, panel and Timeline stay production code.

Offscreen passing is regression evidence for this composition fix.  It is not
physical speaker, real output-device, DPI or strict-present acceptance.
"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from movix.app import FakeAudioDevice
from movix.app.playback import (
    PlaybackClockKind,
    PlaybackStatus,
)
from movix.core import Time
from movix.media import CadenceProbeMode, probe_local_media

pytest.importorskip("PySide6")
pytest.importorskip("av")
pytest.importorskip("movix._native")

from movix.ui.qt import WorkspaceWindow  # noqa: E402
from movix.ui.qt._message_dialog import _MessageDialog  # noqa: E402

from tests.ui.support.semantic import (  # noqa: E402
    WorkspaceDriver,
    close_workspace_preview_runtimes,
)
from tests.ui.test_main_workflow_acceptance import (  # noqa: E402
    _drive_new_project_dialog,
)
from tests.ui.test_qt_media_import_review import (  # noqa: E402
    _run_auto_confirmed_import,
)


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"


def test_first_audio_placement_plays_without_save_reopen(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt._workspace_media_import as review_module
    import movix.ui.qt._workspace_preview as workspace_preview
    import movix.ui.qt.av_preview_controller as controller_module

    project_path = (tmp_path / "first-audio.movix").resolve()
    _drive_new_project_dialog(
        monkeypatch,
        name=project_path.stem,
        location=project_path.parent,
    )

    created_devices: list[FakeAudioDevice] = []

    def _create_device(_parent: object = None) -> FakeAudioDevice:
        device = FakeAudioDevice()
        created_devices.append(device)
        return device

    decoder_type = workspace_preview.PyAVAudioDecoderAdapter
    created_decoders: list[object] = []

    def _create_decoder(parent: object = None) -> object:
        decoder = decoder_type(parent)
        created_decoders.append(decoder)
        return decoder

    # The production composition creates its ports through these module-level
    # adapter names; the controller's port type check resolves the same
    # boundary.  Everything else stays the real PyAV/Qt path.
    monkeypatch.setattr(
        workspace_preview,
        "QtAudioDeviceAdapter",
        _create_device,
    )
    monkeypatch.setattr(
        controller_module,
        "QtAudioDeviceAdapter",
        FakeAudioDevice,
    )
    monkeypatch.setattr(
        workspace_preview,
        "PyAVAudioDecoderAdapter",
        _create_decoder,
    )

    window = WorkspaceWindow()
    window.resize(1_920, 1_080)
    window.show()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        assert window.new_project() is not None
        driver.process_events()

        runtime = window._current_runtime()
        assert runtime is not None and runtime.preview_runtime is not None
        preview_runtime = runtime.preview_runtime
        # The empty Timeline opened an audio-free stack: this is the bug state.
        assert preview_runtime._audio_decoder is None
        assert created_devices == [] and created_decoders == []
        coordinator = preview_runtime.coordinator
        assert coordinator is not None
        assert coordinator.state.clock_kind is PlaybackClockKind.MONOTONIC
        initial_generation = coordinator.state.generation

        # Real import of a real A/V fixture through the formal review dialog.
        media_file = tmp_path / "av_sync_preview.mp4"
        shutil.copy2(_FIXTURES / "av_sync_preview.mp4", media_file)
        real_probe = probe_local_media(
            media_file,
            cadence_probe_mode=CadenceProbeMode.FULL_SCAN,
        )
        monkeypatch.setattr(
            review_module,
            "probe_local_media",
            lambda *args, **kwargs: real_probe,
        )
        assert (
            _run_auto_confirmed_import(window, monkeypatch, media_file)
            is not None
        )
        media = driver.media_panel()
        driver.wait_for(
            lambda: len(media.visible_asset_ids()) == 1,
            description="imported Asset to appear",
        )
        asset_id = media.visible_asset_ids()[0]

        # Real pointer drag from the Media Panel onto the empty Timeline.
        timeline = driver.timeline()
        drop_at = timeline.canvas_global_point(Time.zero())
        media.drag_asset_over(asset_id, (drop_at,))
        media.release_asset_drag(drop_at)
        driver.wait_for(
            lambda: len(timeline.rendered_card_keys()) == 1,
            description="drop to place the first A/V Clip",
        )

        # The refresh that introduces audio must complete the chain once on the
        # same coordinator instead of leaving a video-only stack behind.
        def _audio_refresh_complete() -> bool:
            return (
                preview_runtime._active_admission is None
                and coordinator.state.clock_kind
                is PlaybackClockKind.AUDIO_DEVICE
            )

        driver.wait_for(
            _audio_refresh_complete,
            description="first audio Program admission to complete",
            timeout_ms=30_000,
        )
        driver.wait_for(
            lambda: driver.preview().root.play_enabled,
            description="Program Play control to become enabled",
        )
        assert coordinator is preview_runtime.coordinator
        assert coordinator.state.generation > initial_generation
        assert coordinator.state.device_epoch == 0
        assert coordinator.state.error is None
        assert len(created_devices) == 1 and len(created_decoders) == 1
        device = created_devices[0]

        preview = driver.preview()
        start_position = preview.position()
        preview.click_play()
        driver.wait_for(
            lambda: (
                preview.error_code() is not None
                or preview.is_playing()
            ),
            description="Program Play to start or report a typed error",
            timeout_ms=30_000,
        )
        assert preview.error_code() is None, preview.error_code()
        driver.wait_for(
            lambda: ("start", device.current_epoch) in device.effects,
            description="real decoded audio to reach the output device",
            timeout_ms=30_000,
        )
        driver.wait_for(
            lambda: device.submitted_frame_count > 0,
            description="decoded PCM for the first audio segment",
            timeout_ms=30_000,
        )
        device.advance_frames(4_800)
        driver.wait_for(
            lambda: preview.position() > start_position,
            description="Program position to advance from the device clock",
        )
        assert preview.error_code() is None
        assert coordinator.state.error is None
        preview.click_pause()
        preview.wait_for_playing(False)

        # A later accepted edit refreshes the audio Program again: the ports
        # stay bound exactly once and no worker/device is recreated.
        generation_before_refresh = coordinator.state.generation
        timeline.rename_track(0, "First Audio Track")
        driver.wait_for(
            lambda: (
                preview_runtime._active_admission is None
                and coordinator.state.generation > generation_before_refresh
            ),
            description="second audio Program refresh to complete",
            timeout_ms=30_000,
        )
        assert preview_runtime.coordinator is coordinator
        assert len(created_devices) == 1 and len(created_decoders) == 1
        assert coordinator.state.error is None
        assert preview.error_code() is None

        # Closing the tab releases the attached chain through the owner close
        # order; the Project is dirty only because the test made real edits.
        monkeypatch.setattr(
            _MessageDialog,
            "choose",
            lambda _parent, **_kwargs: "discard",
        )
        driver.close_tab(0)
        driver.wait_for(
            lambda: coordinator.state.playback_status
            is PlaybackStatus.CLOSED,
            description="Preview coordinator to close with the tab",
        )
        assert ("close", device.current_epoch) in device.effects
    finally:
        close_workspace_preview_runtimes(window)
        window.hide()
        window.deleteLater()
        if qt_application is not None:
            qt_application.processEvents()
