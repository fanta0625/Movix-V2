"""A verified Asset never waits for a second whole-file scan.

The product loop under test: an AI rough cut is generated and applied through
the real Workspace controls from two Sources in mixed evidence states - one
``FULL_SCAN_READY`` and one ``FULL_SCAN_PENDING`` - while the background
``FULL_SCAN`` never completes. The Timeline cards publish their real thumbnail
pixels, the Program Monitor reports the real Program duration, the first frame
is accepted and a seek across the cut resolves the other Source. Undo, Redo and
reopening the same Project keep that behaviour.

Pinned here: the persistent ``MediaValidationRecord`` owns the cadence proof, so
the interactive consumers (Media Panel cards, Source placement admission, the
Timeline resource gate and the ``ON_DEMAND_PTS`` Program Preview) never ask the
production observation owner for a whole-file cadence scan of an Asset that is
already verified. The provisional Asset keeps its honest ``unverified``
projection and the ``Verifying media`` stage notice; both follow the persisted
record, never a rescan.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
from fractions import Fraction
from pathlib import Path
from typing import Callable

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV and the native media module are required",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRequest,
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import Time  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _monitor_colors,
    _nearest_frame,
    _reference_frame_colors,
)
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402,F401
    _assistant_ai_scope,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_WAIT_MS = 40_000
_FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "media"
_MEDIA = _FIXTURES / "preview_25fps.mp4"
_CANVAS = (1_920, 1_080)
_READY_ASSET = "asset-interactive-ready"
_PENDING_ASSET = "asset-interactive-pending"
_READY_STREAM = "stream-interactive-ready"
_PENDING_STREAM = "stream-interactive-pending"
_FRAME_IDS = ("a1f1", "a1f2", "a1f3", "a1f4")
_PENDING_FRAME_IDS = ("a2f1", "a2f2", "a2f3", "a2f4")
_VERIFYING = "Verifying media"


def _app():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    return application


def _add_source(
    project,
    *,
    media: Path,
    asset_id: str,
    stream_id: str,
    cadence_probe_mode,
):
    from movix.core import (
        ColorInterpretationOrigin,
        ColorMatrix,
        ColorMetadataField,
        ColorPrimaries,
        ColorRange,
        ColorTransfer,
        LocalSemanticMediaTarget,
        MediaPathFlavor,
        VideoColorInterpretation,
    )
    from movix.media import (
        adapt_probe_to_expected_media_baseline,
        import_probed_asset,
        media_file_identity,
        probe_local_media,
    )

    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=cadence_probe_mode)
    asset = import_probed_asset(
        project,
        probe,
        asset_id=asset_id,
        name=media.stem,
        semantic_media_target=LocalSemanticMediaTarget(
            MediaPathFlavor.WINDOWS,
            str(media.resolve()).replace("\\", "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: stream_id},
        confirmed_stream_ids=(stream_id,),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=asset_id,
            stream_id=asset.get_stream(stream_id).id,
            primaries=ColorPrimaries.BT709,
            transfer=ColorTransfer.BT709,
            matrix=ColorMatrix.BT709,
            range=ColorRange.LIMITED,
            origin=ColorInterpretationOrigin.CONFIRMED,
            confirmed_fields=(
                ColorMetadataField.PRIMARIES,
                ColorMetadataField.TRANSFER,
                ColorMetadataField.MATRIX,
                ColorMetadataField.RANGE,
            ),
            source_size_bytes=stat.st_size,
            source_modified_time_ns=stat.st_mtime_ns,
        )
    )


def _project_file(directory: Path, *, mixed: bool) -> Path:
    """Two real Sources; the second is provisional unless ``mixed`` is off."""

    from movix.core import (
        FrameRate,
        ProgramCanvas,
        ProgramSettings,
        Project,
    )
    from movix.media import CadenceProbeMode

    ready_media = directory / "interactive-ready.mp4"
    pending_media = directory / "interactive-pending.mp4"
    shutil.copy2(_MEDIA, ready_media)
    shutil.copy2(_MEDIA, pending_media)
    project = Project.create(
        name="Interactive verified media",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-interactive-verified-media",
    )
    for media, asset_id, stream_id, mode in (
        (
            ready_media,
            _READY_ASSET,
            _READY_STREAM,
            CadenceProbeMode.FULL_SCAN,
        ),
        (
            pending_media,
            _PENDING_ASSET,
            _PENDING_STREAM,
            CadenceProbeMode.NONE if mixed else CadenceProbeMode.FULL_SCAN,
        ),
    ):
        _add_source(
            project,
            media=media,
            asset_id=asset_id,
            stream_id=stream_id,
            cadence_probe_mode=mode,
        )
    path = directory / "interactive-verified.movix"
    project.save_json(path)
    return path


def _fence(document: dict[str, object]) -> str:
    return "Here it is.\n\n```json\n" + json.dumps(document) + "\n```"


def _analysis_asset(
    asset_id: str,
    stream_id: str,
    frame_ids: tuple[str, ...],
) -> dict[str, object]:
    return {
        "asset_id": asset_id,
        "stream_id": stream_id,
        "frames": [
            {"frame_id": frame_id, "visible": f"colour ramp {frame_id}"}
            for frame_id in frame_ids
        ],
        "description": "A synthetic colour ramp.",
        "tags": ["abstract"],
        "suggested_ranges": [
            {
                "start_seconds": "0",
                "end_seconds": "1",
                "reason": "the ramp is visible here",
            }
        ],
        "limits": ["four static frames only"],
    }


def _analysis_text() -> str:
    return _fence(
        {
            "schema": "movix.ai.visual-analysis.v1",
            "assets": [
                _analysis_asset(_READY_ASSET, _READY_STREAM, _FRAME_IDS),
                _analysis_asset(
                    _PENDING_ASSET,
                    _PENDING_STREAM,
                    _PENDING_FRAME_IDS,
                ),
            ],
            "unsupported": [],
        }
    )


def _plan_text() -> str:
    """One second from each Source; the cut lands at exactly one second."""

    return _fence(
        {
            "schema": "movix.ai.rough-cut.v1",
            "segments": [
                {
                    "asset_id": _READY_ASSET,
                    "stream_id": _READY_STREAM,
                    "source_in_seconds": "0",
                    "source_out_seconds": "1",
                    "audio": "silent",
                    "note": "the verified opening",
                },
                {
                    "asset_id": _PENDING_ASSET,
                    "stream_id": _PENDING_STREAM,
                    "source_in_seconds": "1",
                    "source_out_seconds": "2",
                    "audio": "silent",
                    "note": "the provisional tail",
                },
            ],
            "assumptions": [],
            "unsupported": [],
        }
    )


def _system_text(request: AiChatRequest) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


class _ScriptedProvider:
    """Answer the analysis and generation requests from their own markers."""

    def __init__(self, owner: "_ScriptedProviders") -> None:
        self._owner = owner
        self.requests: list[AiChatRequest] = []

    def stream(
        self,
        request: AiChatRequest,
        *,
        emit: Callable[[AiStreamEvent], None],
        is_cancelled: Callable[[], bool],
    ) -> None:
        self.requests.append(request)
        text = (
            self._owner.analysis_text
            if "movix.ai.visual-analysis.v1" in _system_text(request)
            else self._owner.plan_text
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=text,
            )
        )
        emit(
            AiStreamEvent(
                AiStreamEventKind.REQUEST_FINISHED,
                request.request_id,
                status="finished",
            )
        )

    def probe(self, *, timeout_seconds: float) -> None:
        raise AssertionError("the edit-task flow never probes")


class _ScriptedProviders:
    def __init__(self) -> None:
        self.analysis_text = _analysis_text()
        self.plan_text = _plan_text()
        self.providers: list[_ScriptedProvider] = []

    def factory(self, config, api_key) -> _ScriptedProvider:
        provider = _ScriptedProvider(self)
        self.providers.append(provider)
        return provider

    @property
    def requests(self) -> list[AiChatRequest]:
        return [
            request
            for provider in self.providers
            for request in provider.requests
        ]


def _gateway(tmp_path: Path):
    from tests.ui.support.assistant_ai_fakes import make_assistant_gateway

    providers = _ScriptedProviders()
    gateway, _owner, _keys = make_assistant_gateway(
        tmp_path, providers=providers, vision_model="vision-test"
    )
    return gateway


class _ObservationPort:
    """Guard the production observation port against a redundant full scan."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from movix.media import CadenceProbeMode
        from movix.media import observation_owner as owner_module

        self.full_scan = CadenceProbeMode.FULL_SCAN
        self.modes: list[CadenceProbeMode] = []
        real_observe = owner_module.observe_media_target

        def observe(*args, **kwargs):
            mode = kwargs.get("cadence_probe_mode", CadenceProbeMode.NONE)
            self.modes.append(mode)
            assert mode is not CadenceProbeMode.FULL_SCAN, (
                "an interactive consumer re-scanned a verified Asset"
            )
            return real_observe(*args, **kwargs)

        monkeypatch.setattr(owner_module, "observe_media_target", observe)
        import movix.ui.qt._workspace_media_validation as media_validation

        # The background verification of the provisional Asset never finishes:
        # the interactive evidence must stand on its own.
        monkeypatch.setattr(
            media_validation,
            "build_media_validation_work",
            lambda *_args, **_kwargs: (),
        )


def _open_project(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    mixed: bool,
):
    from movix.ui.qt import WorkspaceWindow

    gateway = _gateway(tmp_path)
    port = _ObservationPort(monkeypatch)
    application = _app()
    source = _project_file(tmp_path, mixed=mixed)
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    preview = driver.preview()
    # The Monitor must show canonical canvas pixels, not a proxy of whatever
    # physical screen the suite runs on.
    preview.use_canonical_preview_raster(_CANVAS)
    return application, window, source, driver, port


def _session(window):
    runtime = window._current_runtime()
    return window.workspace.get_project_session(
        tab_id=runtime.tab_id,
        session_id=runtime.session_id,
    )


def _apply_rough_cut(driver: WorkspaceDriver, window):
    session = _session(window)
    driver.open_assistant()
    driver.wait_for(
        lambda: driver.assistant_presented() == "window",
        description="the assistant window",
    )
    driver.select_assistant_mode("edit")
    driver.select_assistant_asset_scope("project")
    driver.type_assistant_draft("Cut the analyzed opening.")
    driver.click_assistant_send()
    driver.wait_for(
        driver.assistant_edit_task_visible,
        description="the edit-task review",
        timeout_ms=_WAIT_MS,
    )
    driver.click_assistant_edit_task("start")
    driver.wait_for(
        lambda: session.observe().editing.history.entry_count == 1,
        description="the written rough cut",
        timeout_ms=_WAIT_MS,
    )
    # Collapse the floating assistant so the Workspace keeps the real window
    # shortcuts (Undo/Redo/Save) of the user's next action.
    driver.click_assistant_collapse()
    driver.wait_for(
        lambda: driver.assistant_presented() != "window",
        description="the collapsed assistant",
    )
    return session


def _wait_for_preview_frame(driver: WorkspaceDriver) -> None:
    preview = driver.preview()
    driver.wait_for(
        lambda: preview.root.av_state is not None
        and preview.root.av_state.error is None
        and preview.root.av_state.visual_status.value == "frame",
        description="an accepted Program frame",
        observe=lambda: preview.error_code(),
        timeout_ms=_WAIT_MS,
    )


def _assert_reference_frame(preview, reference, frame_index: int) -> None:
    """Pin the exact source frame the Program Monitor decodes.

    The test-side PyAV reference and the product's BT.709 input interpretation
    can differ by a small constant offset that is the same for every frame, so
    the claim is "this is frame N of the media" by nearest colour match.
    """

    shown = _nearest_frame(reference, _monitor_colors(preview))
    assert shown == frame_index, (
        f"the Monitor shows source frame {shown}, expected {frame_index}"
    )


def _card_body_palette(timeline, clip_id: str) -> set[tuple[int, int, int]]:
    """Sample the rendered card face of one Timeline Clip."""

    image = timeline.quick_view.grabWindow()
    left, top, width, height, _card = timeline._card_window_box(clip_id)
    colors: set[tuple[int, int, int]] = set()
    for x in range(int(left) + 3, int(left + width) - 3, 3):
        for y in range(int(top) + 24, int(top + height) - 3, 3):
            color = image.pixelColor(x, y)
            colors.add((color.red(), color.green(), color.blue()))
    return colors


def _assert_visible_thumbnails(
    driver: WorkspaceDriver,
    window,
    clip_ids: tuple[str, ...],
) -> None:
    timeline = driver.timeline()
    driver.wait_for(
        lambda: len(timeline.filmstrip_image_states()) >= 2
        and all(
            visible and status == 1 and source
            for source, status, visible in timeline.filmstrip_image_states()
        ),
        description="loaded, visible filmstrip thumbnails",
        observe=timeline.filmstrip_image_states,
        timeout_ms=_WAIT_MS,
    )
    resource = window._current_runtime().timeline_resource_runtime
    tokens = {visual.token for visual in resource.resource_visuals}
    assert tokens <= {"match", "unverified"}
    assert "pending" not in tokens
    assert len(timeline.rendered_card_keys()) == len(clip_ids)
    for clip_id in clip_ids:
        palette = _card_body_palette(timeline, clip_id)
        # A real decoded ramp has many distinct colours; an empty card face or
        # a placeholder does not.
        assert len(palette) >= 8, (clip_id, sorted(palette)[:4])


def _assert_program_duration(driver: WorkspaceDriver, window, duration) -> None:
    from movix.ui._timecode import _format_timecode

    preview = driver.preview()
    edit_rate = window._current_runtime().preview_runtime._edit_rate
    expected = f"/ {_format_timecode(duration, edit_rate)}"
    driver.wait_for(
        lambda: preview.timecode_text().endswith(expected),
        description=f"Program duration {expected}",
        observe=preview.timecode_text,
        timeout_ms=_WAIT_MS,
    )


def test_mixed_evidence_rough_cut_is_interactive_before_the_full_scan(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    application, window, source, driver, port = _open_project(
        tmp_path, monkeypatch, mixed=True
    )
    try:
        session = _apply_rough_cut(driver, window)
        state = session.observe()
        assert state.editing.history.next_undo.name == "AI rough cut"
        assert state.project.timeline.duration == Time.seconds(2)
        assert all(
            clip.id.startswith("ai-clip")
            for clip in state.project.timeline.clips
        )

        # The Program Monitor reports the real duration and shows real pixels
        # while the whole-file verification is still unfinished.
        _assert_program_duration(driver, window, Time.seconds(2))
        _wait_for_preview_frame(driver)
        assert driver.preview().error_code() is None
        reference = _reference_frame_colors()
        _assert_reference_frame(driver.preview(), reference, 0)
        # The provisional Asset keeps its honest stage notice and evidence.
        assert driver.preview().stage_status_text() == _VERIFYING
        assert (
            session.observe()
            .project.get_asset(_PENDING_ASSET)
            .validation.is_full_scan_ready
            is False
        )

        # Both Clips publish real thumbnails and nothing stays pending.
        clip_ids = tuple(
            clip.id for clip in state.project.timeline.clips
        )
        _assert_visible_thumbnails(driver, window, clip_ids)

        # A seek across the cut resolves the second Source's own frame.
        driver.preview().seek_to_time(Time.seconds(1))
        driver.wait_for(
            lambda: driver.preview().root.av_state is not None
            and driver.preview().root.av_state.position == Time.seconds(1)
            and driver.preview().root.av_state.visual_status.value == "frame",
            description="the accepted frame at the cut",
            observe=driver.preview().position,
            timeout_ms=_WAIT_MS,
        )
        _assert_reference_frame(driver.preview(), reference, 25)

        # Undo/Redo stay one transaction and keep the same behaviour.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: session.observe().editing.history.can_undo is False
            and session.observe().editing.history.can_redo is True
            and not session.observe().project.timeline.clips,
            description="the undone rough cut",
            timeout_ms=_WAIT_MS,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: session.observe().editing.history.can_undo is True
            and session.observe().project.timeline.duration
            == Time.seconds(2),
            description="the redone rough cut",
            timeout_ms=_WAIT_MS,
        )
        _assert_program_duration(driver, window, Time.seconds(2))
        _wait_for_preview_frame(driver)
        _assert_visible_thumbnails(driver, window, clip_ids)

        # The cut is an ordinary Project edit: saving and reopening it must
        # re-prove the container index instead of rescanning verified media.
        driver.save_current_project()
        driver.wait_for(
            lambda: session.observe().state.is_dirty is False,
            description="the saved rough cut",
            timeout_ms=_WAIT_MS,
        )
        driver.close_tab_with_discard(0)
        application.processEvents()
        assert window.open_project(source) is not None
        driver = WorkspaceDriver(window, application=application)
        driver.preview().use_canonical_preview_raster(_CANVAS)
        _assert_program_duration(driver, window, Time.seconds(2))
        _wait_for_preview_frame(driver)
        _assert_reference_frame(driver.preview(), reference, 0)
        reopened_ids = tuple(
            clip.id
            for clip in _session(window).observe().project.timeline.clips
        )
        _assert_visible_thumbnails(driver, window, reopened_ids)
        assert port.modes
        assert all(mode is not port.full_scan for mode in port.modes)
    finally:
        if window.workspace.observe().tabs:
            WorkspaceDriver(
                window, application=application
            ).close_tab_with_discard(0)
        _dispose_window(window, application)


def test_verified_media_shows_no_verifying_notice_without_a_rescan(
    qt_application,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The stage notice follows the record, not the request cadence."""

    application, window, _source, driver, port = _open_project(
        tmp_path, monkeypatch, mixed=False
    )
    try:
        session = _apply_rough_cut(driver, window)
        assert session.observe().project.timeline.duration == Time.seconds(2)
        _assert_program_duration(driver, window, Time.seconds(2))
        _wait_for_preview_frame(driver)
        # Every admitted Asset is verified, so no "Verifying media" notice can
        # appear - even though Preview never asks for whole-file cadence
        # evidence and the port never saw a ``FULL_SCAN`` request.
        assert driver.preview().stage_status_text() != _VERIFYING
        assert port.modes
        assert all(mode is not port.full_scan for mode in port.modes)
    finally:
        if window.workspace.observe().tabs:
            WorkspaceDriver(
                window, application=application
            ).close_tab_with_discard(0)
        _dispose_window(window, application)
