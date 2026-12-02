"""Direct edit over real decoded media: the committed cut really plays.

The provider is the only fake here. Probe/import admission, Asset observation,
Project compile, PyAV decode, compositing, the Program Monitor and the one
editing transaction are production code, and the media is the real 160x96
``preview_25fps.mp4`` fixture whose every frame paints a different colour ramp.
A sampled Monitor pixel therefore identifies the source frame the Monitor is
really showing, so these tests cannot pass by presenting a Clip, a hidden
Preview button or an unrelated status line.

Pinned here: after one Direct edit message the Program Monitor reports the new
duration, seeks to the right source frame on both sides of the cut, plays across
the cut, and Undo/Redo restore both the Project and a playable Program. The
second test keeps the background FULL_SCAN pending, edits anyway, and then
releases the verification: the evidence commit must not disturb the committed
edit, the assistant message, or playback.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
import json
import os
from pathlib import Path
import shutil
import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded Direct-edit path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiChatRole,
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import (  # noqa: E402
    ClipTransform,
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    MediaValidationState,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    TimeRange,
    TrackKind,
    VideoColorInterpretation,
)
from movix.core._clip import ElementKind  # noqa: E402
from movix.core._placement import PlacementComponent  # noqa: E402
from movix.editing import (  # noqa: E402
    AddTrackEdit,
    PlaceClipsEdit,
    SetMainMediaTrackEdit,
    build_edit_candidate,
)
from movix.media import (  # noqa: E402
    CadenceProbeMode,
    adapt_probe_to_expected_media_baseline,
    import_probed_asset,
    media_file_identity,
    probe_local_media,
)
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.assistant_ai_fakes import (  # noqa: E402
    make_assistant_gateway,
)
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _monitor_colors,
    _nearest_frame,
    _reference_frame_colors,
)
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402,F401
    _assistant_ai_scope,
    _open_assistant,
    _session,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_MEDIA_ROOT = _FIXTURES / _MEDIA_NAME
_ASSET_ID = "asset-channel-edit"
_STREAM_ID = "stream-channel-edit"
_EDIT_RATE = FrameRate(25, 1)
_CANVAS = (1_920, 1_080)
# The real 160x96 picture is placed with the same frame-size default the
# product uses, so the shared reference sampler of the candidate media test can
# read the Monitor's picture pixels at its documented positions.
_FIT_SCALE = Fraction(45, 4)
_WAIT_MS = 40_000
_CONTEXT_MARKER = "AUTHORIZED TIMELINE CONTEXT (JSON, movix.ai.chat-edit.v1):\n"


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS if os.name == "nt" else MediaPathFlavor.POSIX
    )


def _video_component(
    element_id: str, source: TimeRange, transform: ClipTransform
) -> PlacementComponent:
    return PlacementComponent(
        element_id,
        _ASSET_ID,
        _STREAM_ID,
        ElementKind.VIDEO,
        source,
        presentation_offset=Time.zero(),
        stream_duration=Time.seconds(2),
        video_transform=transform,
    )


def _project_file(
    directory: Path,
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.FULL_SCAN,
) -> Path:
    """One real Asset cut into two adjacent Clips on one Media Track."""

    media = directory / _MEDIA_NAME
    shutil.copy2(_MEDIA_ROOT, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=cadence_probe_mode)
    project = Project.create(
        name="Direct edit media",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            _EDIT_RATE,
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-direct-edit-media",
    )
    asset = import_probed_asset(
        project,
        probe,
        asset_id=_ASSET_ID,
        name="Ramp media",
        semantic_media_target=LocalSemanticMediaTarget(
            _flavor(),
            str(media.resolve()).replace(os.sep, "/"),
        ),
        expected_media_baseline=adapt_probe_to_expected_media_baseline(
            probe,
            file_identity=media_file_identity(stat),
            size_bytes=stat.st_size,
            modified_time_ns=stat.st_mtime_ns,
        ),
        stream_ids={0: _STREAM_ID},
        confirmed_stream_ids=(_STREAM_ID,),
    )
    project.set_color_interpretation(
        VideoColorInterpretation(
            asset_id=_ASSET_ID,
            stream_id=asset.get_stream(_STREAM_ID).id,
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
    transform = ClipTransform(scale=_FIT_SCALE)
    project = build_edit_candidate(
        project,
        (
            AddTrackEdit(kind=TrackKind.MEDIA, name="V1", track_id="track-v1"),
            SetMainMediaTrackEdit("track-v1"),
            PlaceClipsEdit(
                components=(
                    _video_component(
                        "clip-1-v",
                        TimeRange(Time.zero(), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip-1",
                name="First second",
                track_id="track-v1",
                at=Time.zero(),
                primary_element_id="clip-1-v",
            ),
            PlaceClipsEdit(
                components=(
                    _video_component(
                        "clip-2-v",
                        TimeRange(Time.seconds(1), Time.seconds(1)),
                        transform,
                    ),
                ),
                clip_id="clip-2",
                name="Second second",
                track_id="track-v1",
                at=Time.seconds(1),
                primary_element_id="clip-2-v",
            ),
        ),
    )
    path = directory / "direct-edit-media.movix"
    project.save_json(path)
    return path


def _open_workspace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    gateway,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.FULL_SCAN,
):
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    source = _project_file(tmp_path, cadence_probe_mode=cadence_probe_mode)
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    preview = driver.preview()
    preview.use_canonical_preview_raster(_CANVAS)
    return application, window, source, driver, preview


def _system_text(request) -> str:
    return "\n".join(
        message.content
        for message in request.messages
        if message.role is AiChatRole.SYSTEM
    )


def _payload(request) -> dict[str, object]:
    system = _system_text(request)
    index = system.find(_CONTEXT_MARKER)
    if index < 0:
        raise AssertionError("the request carried no Chat edit context")
    return json.loads(system[index + len(_CONTEXT_MARKER):])


def _document(payload, operations) -> str:
    return (
        "Here is the edit.\n\n```json\n"
        + json.dumps(
            {
                "schema": "movix.ai.chat-edit.v1",
                "authorization_id": payload["authorization_id"],
                "target": {
                    "project_id": payload["target"]["project_id"],
                    "sequence_id": payload["target"]["sequence_id"],
                    "timeline_id": payload["target"]["timeline_id"],
                    "editing_version": payload["target"]["editing_version"],
                },
                "operations": operations,
                "assumptions": [],
                "unsupported": [],
                "warnings": [],
            },
            ensure_ascii=False,
        )
        + "\n```"
    )


def _record(clip: dict[str, object]) -> dict[str, str]:
    return {
        "start": str(clip["record_start_seconds"]),
        "duration": str(clip["record_duration_seconds"]),
    }


class _CommandProvider:
    """Answer a Direct edit request from its own frozen command text.

    The trim answer names the second Clip from the frozen context; the rename
    answer proves that a second, independent message writes its own transaction.
    """

    def __init__(self, requests: list[object]) -> None:
        self.requests = requests

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        payload = _payload(request)
        command = str(payload.get("command", ""))
        if "rename" in command:
            operations = [
                {
                    "id": "op-rename",
                    "kind": "rename_track",
                    "track_id": payload["tracks"][0]["track_id"],
                    "name": "Dialogue",
                }
            ]
        else:
            clip = next(
                item
                for item in payload["clips"]
                if item["clip_id"] == "clip-2"
            )
            operations = [
                {
                    "id": "op-trim",
                    "kind": "trim_end",
                    "clip_id": "clip-2",
                    "track_id": clip["track_id"],
                    "record_range": _record(clip),
                    "new_record_end": "1.48",
                }
            ]
        emit(
            AiStreamEvent(
                AiStreamEventKind.TEXT_DELTA,
                request.request_id,
                text=_document(payload, operations),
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
        raise AssertionError("the Direct edit flow never probes")


class _Providers:
    def __init__(self) -> None:
        self.requests: list[object] = []

    def provider_factory(self, config, api_key) -> _CommandProvider:
        return _CommandProvider(self.requests)


def _send_direct_edit(driver: WorkspaceDriver, text: str) -> None:
    driver.select_assistant_mode("command")
    driver.type_assistant_draft(text)
    driver.click_assistant_send()


def _wait_written(driver: WorkspaceDriver) -> None:
    driver.wait_for(
        lambda: driver.assistant_candidate_visible()
        and driver.assistant_candidate_texts()[0] == "Chat edit (written)",
        description="the written Direct edit",
        timeout_ms=_WAIT_MS,
    )


def _frame_at(
    driver: WorkspaceDriver,
    preview,
    *,
    program_time: Time,
    source_frame: int,
    reference,
) -> None:
    """Seek the Program Monitor and pin the source frame it decodes."""

    preview.seek_to_time(program_time)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == program_time,
        description=f"an accepted Program frame at {program_time!r}",
        observe=preview.position,
        timeout_ms=_WAIT_MS,
    )
    shown = _nearest_frame(reference, _monitor_colors(preview))
    assert shown == source_frame, (
        f"the Monitor shows source frame {shown} at {program_time!r}, "
        f"expected {source_frame}"
    )


def _go_watch_the_monitor(driver: WorkspaceDriver, window) -> None:
    """Leave the assistant and make the Program Monitor the active surface.

    Presenting the floating assistant deactivates the Workspace window, and the
    Product transport only plays while its window is active. Collapsing the
    assistant is the real user action before watching the cut, and it must leave
    the already committed edit untouched.
    """

    driver.click_assistant_collapse()
    driver.wait_for(
        lambda: driver.assistant_presented() == "hidden",
        description="the collapsed assistant",
        timeout_ms=_WAIT_MS,
    )
    window.activateWindow()
    driver.wait_for(
        lambda: window.isActiveWindow(),
        description="the activated Workspace window",
        timeout_ms=_WAIT_MS,
    )


def _play_across(
    driver: WorkspaceDriver,
    preview,
    *,
    start: Time,
    target: Time,
) -> None:
    preview.seek_to_time(start)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None,
        description="a frame before playback",
        timeout_ms=_WAIT_MS,
    )
    driver.wait_for(
        lambda: preview.root.play_enabled,
        description="the Preview Play control",
        timeout_ms=_WAIT_MS,
    )
    preview.click_play()
    preview.wait_for_playing(True, timeout_ms=_WAIT_MS)
    driver.wait_for(
        lambda: preview.position() is not None
        and preview.position() > target,
        description=f"playback past {target!r}",
        observe=preview.position,
        timeout_ms=_WAIT_MS,
    )
    preview.click_pause()
    preview.wait_for_playing(False, timeout_ms=_WAIT_MS)


# -- the committed cut really plays ---------------------------------------


def test_direct_edit_commit_plays_the_real_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    reference = _reference_frame_colors()
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.program_duration() == Time.seconds(2),
            description="the committed two-second Program",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        # Before the edit, both sides of the cut decode the real media.
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(12, _EDIT_RATE),
            source_frame=12,
            reference=reference,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(30, _EDIT_RATE),
            source_frame=30,
            reference=reference,
        )

        _open_assistant(driver)
        _send_direct_edit(driver, "trim the second clip to 1.48 seconds")
        _wait_written(driver)
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(Fraction(37, 25)),
            description="the committed Program duration",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        # The cut is still at 1 s and both sides still show the right source
        # frame; the trimmed side is now the media's own frame 36 at 1.44 s.
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(12, _EDIT_RATE),
            source_frame=12,
            reference=reference,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(30, _EDIT_RATE),
            source_frame=30,
            reference=reference,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(36, _EDIT_RATE),
            source_frame=36,
            reference=reference,
        )
        session = _session(window)
        after_edit = session.observe()
        assert after_edit.editing.history.next_undo.name == "AI chat edit"
        # Watching the committed cut: collapse the assistant (which must not
        # undo the write) and play on the real Program Monitor.
        _go_watch_the_monitor(driver, window)
        assert preview.program_duration() == Time.seconds(Fraction(37, 25))
        assert session.observe().editing.history.next_undo.name == "AI chat edit"
        _play_across(
            driver,
            preview,
            start=Time.seconds(Fraction(4, 5)),
            target=Time.seconds(Fraction(11, 10)),
        )
        assert preview.has_preview_image() is True

        # Undo restores the full two seconds, including the frame that only
        # exists in the untrimmed Clip.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(2),
            description="the undone Program duration",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(45, _EDIT_RATE),
            source_frame=45,
            reference=reference,
        )
        _play_across(
            driver,
            preview,
            start=Time.seconds(Fraction(3, 5)),
            target=Time.seconds(Fraction(9, 10)),
        )

        # Redo restores the trimmed Program and it plays again.
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(Fraction(37, 25)),
            description="the redone Program duration",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(30, _EDIT_RATE),
            source_frame=30,
            reference=reference,
        )
        _play_across(
            driver,
            preview,
            start=Time.seconds(1),
            target=Time.seconds(Fraction(7, 5)),
        )
        assert preview.has_preview_image() is True
    finally:
        _dispose_window(window, app)


def test_a_pending_full_scan_does_not_disturb_the_committed_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    import movix.ui.qt._workspace_media_validation as media_validation

    real_work = media_validation.build_media_validation_work
    gate = {"released": False}

    def gated(project, scope):
        if not gate["released"]:
            return ()
        return real_work(project, scope)

    monkeypatch.setattr(media_validation, "build_media_validation_work", gated)

    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path,
        monkeypatch,
        gateway=gateway,
        cadence_probe_mode=CadenceProbeMode.NONE,
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    reference = _reference_frame_colors()
    session = _session(window)
    try:
        driver.wait_for(
            lambda: session.observe()
            .project.get_asset(_ASSET_ID)
            .validation.state
            is MediaValidationState.FULL_SCAN_PENDING,
            description="the provisional Asset",
            timeout_ms=_WAIT_MS,
        )
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(2),
            description="the provisional Program duration",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )

        _open_assistant(driver)
        _send_direct_edit(driver, "trim the second clip to 1.48 seconds")
        _wait_written(driver)
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(Fraction(37, 25)),
            description="the committed Program while verification is pending",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        # Provisional media still plays real on-demand frames.
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(12, _EDIT_RATE),
            source_frame=12,
            reference=reference,
        )

        # Release the verification and start it through a real, accepted edit.
        gate["released"] = True
        _send_direct_edit(driver, "rename this track to Dialogue")
        _wait_written(driver)
        driver.wait_for(
            lambda: session.observe()
            .project.timeline.get_track("track-v1")
            .name
            == "Dialogue",
            description="the committed rename",
            timeout_ms=_WAIT_MS,
        )
        driver.wait_for(
            lambda: session.observe()
            .project.get_asset(_ASSET_ID)
            .validation.state
            is MediaValidationState.FULL_SCAN_READY,
            description="the finished background verification",
            timeout_ms=_WAIT_MS,
        )
        # The evidence commit changes the Asset evidence, not the committed
        # edit: both Clips, their ranges and the Program duration stay exact.
        verified = session.observe().project
        assert verified.timeline.get_track("track-v1").name == "Dialogue"
        assert verified.timeline.get_clip("clip-2").timeline_range == (
            TimeRange(Time.seconds(1), Time.seconds(Fraction(12, 25)))
        )
        assert verified.timeline.get_track("track-v1").items[0].id == "clip-1"
        assert preview.program_duration() == Time.seconds(Fraction(37, 25))
        # The assistant message is still the written one, not a stale plan.
        title, _summary, _state = driver.assistant_candidate_texts()
        assert title == "Chat edit (written)"
        # Watching the verified cut: the assistant leaves without undoing it.
        _go_watch_the_monitor(driver, window)
        assert preview.program_duration() == Time.seconds(Fraction(37, 25))
        assert (
            session.observe().editing.history.next_undo.name == "Verify Media"
        )
        # And the verified media still plays the committed cut.
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(30, _EDIT_RATE),
            source_frame=30,
            reference=reference,
        )
        _play_across(
            driver,
            preview,
            start=Time.seconds(Fraction(4, 5)),
            target=Time.seconds(Fraction(11, 10)),
        )
        assert preview.has_preview_image() is True
    finally:
        gate["released"] = True
        _dispose_window(window, app)
