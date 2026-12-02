"""Direct edit over real decoded media: the widened command families.

The provider is the only fake here. Probe/import admission, Project compile,
PyAV decode, the shared compositor (transitions, opacity keyframes, caption
rasterization), the Program Monitor and the one editing transaction are
production code, and the media is the real 160x96 ``preview_25fps.mp4`` fixture
whose every frame paints a different colour ramp. A sampled Monitor pixel
therefore identifies what the Monitor is really showing, so these tests cannot
pass by presenting a Clip, a status line or an unrelated widget.

Pinned here: one Direct-edit message can add a centred Cross Dissolve at an
existing cut (the cut frame is a real blend of both source frames and Undo
restores the hard cut), fade a Clip out through opacity keyframes (the last
frame really goes dark and Undo restores it), split a Clip at the playhead (the
Timeline shows three cards and both sides still decode the right source frame),
and add a caption cue that really rasterizes on the Program canvas.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
    ),
    reason="PySide6 and PyAV are required for the decoded Direct-edit path",
)

from movix.app._ai_provider import (  # noqa: E402
    AiStreamEvent,
    AiStreamEventKind,
)
from movix.core import (  # noqa: E402
    AnimatableParameter,
    CaptionLanguage,
    CaptionStyle,
    Project,
    Time,
)
from movix.editing import (  # noqa: E402
    AddCaptionTrackEdit,
    SetMainCaptionTrackEdit,
    build_edit_candidate,
)
from tests.ui.support.assistant_ai_fakes import (  # noqa: E402
    make_assistant_gateway,
)
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_workspace_assistant_candidate_media_semantic import (  # noqa: E402
    _monitor_colors,
    _reference_frame_colors,
)
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402
    _open_assistant,
    _session,
)
from tests.ui.test_qt_workspace_assistant_chat_edit_media_semantic import (  # noqa: E402
    _CANVAS,
    _EDIT_RATE,
    _document,
    _frame_at,
    _open_workspace,
    _payload,
    _send_direct_edit,
    _wait_written,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_WAIT_MS = 40_000
_CAPTION_TRACK_ID = "caption-coverage"
_CAPTION_TEXT = "MOVIX CAPTION"
# The default caption style sits at 9/10 of the canvas with a 6% font, so the
# rasterized text lives inside this band of the 1920x1080 Program canvas.
_CAPTION_BAND_TOP = 900
_CAPTION_BAND_BOTTOM = 1_040
_CAPTION_BAND_LEFT = 760
_CAPTION_BAND_RIGHT = 1_160


class _CoverageProvider:
    """Answer one Direct edit request from its own frozen command text."""

    def __init__(self, requests: list[object]) -> None:
        self.requests = requests

    def stream(self, request, *, emit, is_cancelled) -> None:
        self.requests.append(request)
        payload = _payload(request)
        operations = _operations_for(str(payload.get("command", "")), payload)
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

    def provider_factory(self, config, api_key) -> _CoverageProvider:
        return _CoverageProvider(self.requests)


def _clip(payload, clip_id: str) -> dict[str, object]:
    return next(
        item for item in payload["clips"] if item["clip_id"] == clip_id
    )


def _record(clip: dict[str, object]) -> dict[str, str]:
    return {
        "start": str(clip["record_start_seconds"]),
        "duration": str(clip["record_duration_seconds"]),
    }


def _operations_for(
    command: str, payload
) -> list[dict[str, object]]:
    """The one closed answer each test's instruction means."""

    second = _clip(payload, "clip-2")
    if "dissolve" in command:
        return [
            {
                "id": "op-dissolve",
                "kind": "add_transition",
                "track_id": second["track_id"],
                "left_clip_id": "clip-1",
                "right_clip_id": "clip-2",
                "duration_frames": 5,
            }
        ]
    if "opacity" in command:
        return [
            {
                "id": "op-fade",
                "kind": "add_keyframes",
                "clip_id": "clip-2",
                "track_id": second["track_id"],
                "record_range": _record(second),
                "parameter": "opacity",
                "keyframes": [
                    {"time": "@clip_start", "value": "1"},
                    {"time": "@clip_end", "value": "0"},
                ],
            }
        ]
    if "caption" in command:
        return [
            {
                "id": "op-caption",
                "kind": "add_caption_cue",
                "track_id": _CAPTION_TRACK_ID,
                "text": _CAPTION_TEXT,
                "range": {"start": "1.4", "end": "1.8"},
            }
        ]
    if "split" in command:
        return [
            {
                "id": "op-split",
                "kind": "split_clip",
                "clip_id": "clip-2",
                "track_id": second["track_id"],
                "record_range": _record(second),
                "at": "@playhead",
            }
        ]
    raise AssertionError(f"unexpected Direct edit instruction: {command!r}")


def _sample(preview) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    return _monitor_colors(preview)


def _distance(
    left: tuple[tuple[int, int, int], ...],
    right: tuple[tuple[int, int, int], ...],
) -> int:
    return sum(
        abs(actual - expected)
        for left_sample, right_sample in zip(left, right)
        for actual, expected in zip(left_sample, right_sample)
    )


def _pure_frame_distance(
    samples,
    reference,
    frames: tuple[int, ...] = (20, 21, 22, 23, 24, 25, 26, 27, 28),
) -> tuple[int, int]:
    """The nearest single source frame, and the Program frame's distance.

    ``_nearest_frame`` pins a plain frame at a small distance; a frame that no
    single source frame explains is what a transition is supposed to look like.
    """

    distances = [
        (_distance(samples, reference[index]), index) for index in frames
    ]
    return min(distances)


def _seek(driver, preview, program_time: Time) -> None:
    preview.seek_to_time(program_time)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == program_time,
        description=f"an accepted Program frame at {program_time!r}",
        observe=preview.position,
        timeout_ms=_WAIT_MS,
    )


def _transitions(window, session) -> tuple[object, ...]:
    del window
    return session.observe().project.timeline.transitions


# -- the widened families over real media ---------------------------------


def test_a_direct_edit_cross_dissolve_really_blends_the_cut(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    reference = _reference_frame_colors()
    session = _session(window)
    cut = Time.frames(25, _EDIT_RATE)
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.program_duration() == Time.seconds(2),
            description="the committed two-second Program",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(12, _EDIT_RATE),
            source_frame=12,
            reference=reference,
        )
        _open_assistant(driver)
        _send_direct_edit(
            driver, "add a short cross dissolve between the two clips"
        )
        _wait_written(driver)
        title, summary, state = driver.assistant_candidate_texts()
        assert title == "Chat edit (written)"
        # The visible summary names the operation, its Targets and the one step.
        assert "add_transition" in summary
        assert "cross dissolve of 5 frames" in summary
        assert "Clip clip-1, clip-2" in summary
        assert "One editing step: AI chat edit" in summary
        assert "Undo is available" in summary
        assert "no second Apply" in state
        driver.wait_for(
            lambda: preview.program_duration() == Time.seconds(2),
            description="the Program duration after the dissolve",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        assert len(_transitions(window, session)) == 1
        assert session.observe().editing.history.next_undo.name == (
            "AI chat edit"
        )

        _seek(driver, preview, cut)
        blended = _sample(preview)
        # The cut frame is a real mixture: no single source frame explains it,
        # while outside the transition the plain frames pin exactly.
        distance, nearest = _pure_frame_distance(blended, reference)
        assert distance >= 40, (
            "the dissolve showed a plain source frame instead of a blend "
            f"(frame {nearest} at {distance})"
        )

        # Outside the 5-frame transition the Program still shows plain frames.
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(22, _EDIT_RATE),
            source_frame=22,
            reference=reference,
        )
        _frame_at(
            driver,
            preview,
            program_time=Time.frames(28, _EDIT_RATE),
            source_frame=28,
            reference=reference,
        )

        # One Undo restores the hard cut, one Redo the same dissolve.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: len(_transitions(window, session)) == 0,
            description="the undone dissolve",
            timeout_ms=_WAIT_MS,
        )
        _frame_at(
            driver,
            preview,
            program_time=cut,
            source_frame=25,
            reference=reference,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: len(_transitions(window, session)) == 1,
            description="the redone dissolve",
            timeout_ms=_WAIT_MS,
        )
        _seek(driver, preview, cut)
        assert _pure_frame_distance(_sample(preview), reference)[0] >= 40
    finally:
        _dispose_window(window, app)

def _brightness(samples) -> int:
    return sum(
        channel
        for sample in samples
        for channel in sample
    )


def test_opacity_keyframes_really_fade_the_committed_clip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    reference = _reference_frame_colors()
    session = _session(window)
    start_of_fade = Time.frames(26, _EDIT_RATE)
    end_of_fade = Time.frames(49, _EDIT_RATE)
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="the committed Program",
            timeout_ms=_WAIT_MS,
        )
        _open_assistant(driver)
        _send_direct_edit(
            driver,
            "fade the second clip out with opacity keyframes",
        )
        _wait_written(driver)
        assert session.observe().editing.history.next_undo.name == (
            "AI chat edit"
        )
        animation = session.observe().project.timeline.get_clip(
            "clip-2"
        ).compositing.animation
        assert animation is not None
        assert animation.track(AnimatableParameter.OPACITY) is not None

        # The writing is real: the Clip is still the same source range, but the
        # Program canvas really darkens towards the end of the Clip.
        _seek(driver, preview, start_of_fade)
        faded_start = _sample(preview)
        _seek(driver, preview, end_of_fade)
        faded_end = _sample(preview)
        assert _brightness(faded_end) * 3 < _brightness(faded_start), (
            "the opacity keyframes did not fade the Program canvas "
            f"({faded_start} -> {faded_end})"
        )
        assert max(faded_end[0]) <= 40 and max(faded_end[1]) <= 40, (
            f"the end of the fade is not dark: {faded_end}"
        )

        # One Undo restores the plain, fully opaque frame.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: (
                session.observe().project.timeline.get_clip(
                    "clip-2"
                ).compositing.animation
                is None
            ),
            description="the undone opacity keyframes",
            timeout_ms=_WAIT_MS,
        )
        _frame_at(
            driver,
            preview,
            program_time=end_of_fade,
            source_frame=49,
            reference=reference,
        )
        assert _brightness(_sample(preview)) > _brightness(faded_start)
    finally:
        _dispose_window(window, app)


def test_a_split_at_the_playhead_leaves_three_real_clips(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    reference = _reference_frame_colors()
    session = _session(window)
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="the committed Program",
            timeout_ms=_WAIT_MS,
        )
        driver.timeline().select_clip("clip-2")
        _seek(driver, preview, Time.frames(37, _EDIT_RATE))
        _open_assistant(driver)
        _send_direct_edit(driver, "split the selected clip at the playhead")
        _wait_written(driver)
        track = session.observe().project.timeline.get_track("track-v1")
        assert len(track.items) == 3
        assert session.observe().editing.history.next_undo.name == (
            "AI chat edit"
        )
        # Both sides of the new cut still decode their own source frame.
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
            program_time=Time.frames(45, _EDIT_RATE),
            source_frame=45,
            reference=reference,
        )
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: len(
                session.observe().project.timeline.get_track("track-v1").items
            )
            == 2,
            description="the undone split",
            timeout_ms=_WAIT_MS,
        )
    finally:
        _dispose_window(window, app)

# -- captions --------------------------------------------------------------


def _caption_font_family() -> str:
    """One installed family that covers the fixture cue text."""

    from movix.core import CaptionFont
    from movix.media import caption_font_families, caption_missing_glyphs

    installed = {
        family.lower(): family for family in caption_font_families()
    }
    for candidate in ("Segoe UI", "Arial", "Calibri", "DejaVu Sans"):
        family = installed.get(candidate.lower())
        if family is None:
            continue
        if not caption_missing_glyphs(CaptionFont(family), (_CAPTION_TEXT,)):
            return family
    pytest.skip("no installed caption font covers the fixture cue text")
    raise AssertionError("unreachable")


def _caption_project_file(directory: Path) -> Path:
    """The real media fixture plus one empty main Caption Track."""

    from tests.ui.test_qt_workspace_assistant_chat_edit_media_semantic import (
        _project_file,
    )

    source = _project_file(directory)
    project = Project.load_json(source)
    project = build_edit_candidate(
        project,
        (
            AddCaptionTrackEdit(
                track_id=_CAPTION_TRACK_ID,
                name="C1",
                language=CaptionLanguage("en"),
                style=CaptionStyle.default(font_family=_caption_font_family()),
            ),
            SetMainCaptionTrackEdit(_CAPTION_TRACK_ID),
        ),
    )
    project.save_json(source)
    return source


def _open_project_workspace(source: Path, gateway):
    """Open one prepared Project in the real Workspace window."""

    from PySide6.QtWidgets import QApplication

    from movix.ui.qt import WorkspaceWindow

    application = QApplication.instance()
    if application is None:
        raise AssertionError("tests/ui/conftest.py must own QApplication")
    window = WorkspaceWindow(_assistant_ai_gateway=gateway)
    window.resize(1_920, 1_080)
    window.show()
    assert window.open_project(source) is not None
    driver = WorkspaceDriver(window, application=application)
    preview = driver.preview()
    preview.use_canonical_preview_raster(_CANVAS)
    return application, window, driver, preview


def _caption_band(preview) -> tuple[tuple[int, int, int], ...]:
    """Every sampled pixel of the band the default caption style paints in."""

    samples = []
    for y in range(_CAPTION_BAND_TOP, _CAPTION_BAND_BOTTOM, 4):
        for x in range(_CAPTION_BAND_LEFT, _CAPTION_BAND_RIGHT, 8):
            color = preview.displayed_pixel_rgb(x, y)
            if color is None:
                raise AssertionError(
                    "the Monitor shows no accepted Program frame"
                )
            samples.append(color)
    return tuple(samples)


def _white_pixels(samples) -> int:
    return sum(
        1 for sample in samples if min(sample) >= 190
    )


def test_a_direct_edit_caption_cue_really_paints_the_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    source = _caption_project_file(tmp_path)
    app, window, driver, preview = _open_project_workspace(source, gateway)
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    session = _session(window)
    cue_time = Time.frames(35, _EDIT_RATE)
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image(),
            description="the committed Program",
            timeout_ms=_WAIT_MS,
        )
        _seek(driver, preview, cue_time)
        before = _caption_band(preview)
        assert _white_pixels(before) == 0

        _open_assistant(driver)
        _send_direct_edit(
            driver, "add a caption cue over the second clip"
        )
        _wait_written(driver)
        cues = session.observe().project.timeline.get_track(
            _CAPTION_TRACK_ID
        ).caption_cues
        assert [cue.text for cue in cues] == [_CAPTION_TEXT]
        assert session.observe().editing.history.next_undo.name == (
            "AI chat edit"
        )

        # The committed cue is really rasterized on the Program canvas: the
        # same video frame now carries white glyph pixels.
        _seek(driver, preview, cue_time)
        after = _caption_band(preview)
        changed = [
            (new, old)
            for new, old in zip(after, before)
            if new != old
        ]
        assert len(changed) >= 150, (
            f"the caption cue painted too few pixels ({len(changed)})"
        )
        assert _white_pixels(after) >= 20, "the caption text is not visible"
        assert max(
            max(abs(new - old) for new, old in zip(now, then))
            for now, then in changed
        ) >= 100

        # One Undo removes the cue and its pixels; one Redo restores both.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: session.observe()
            .project.timeline.get_track(_CAPTION_TRACK_ID)
            .caption_cues
            == (),
            description="the undone caption cue",
            timeout_ms=_WAIT_MS,
        )
        _seek(driver, preview, cue_time)
        assert _caption_band(preview) == before
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: len(
                session.observe()
                .project.timeline.get_track(_CAPTION_TRACK_ID)
                .caption_cues
            )
            == 1,
            description="the redone caption cue",
            timeout_ms=_WAIT_MS,
        )
        _seek(driver, preview, cue_time)
        assert _white_pixels(_caption_band(preview)) >= 20
    finally:
        _dispose_window(window, app)



def test_a_failed_transition_proof_writes_nothing_then_a_retry_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The handle proof precedes the write: a decode failure commits nothing."""

    from movix.app import _transition_admission as admission_module
    from movix.media import MediaError

    gateway, _providers, _keys = make_assistant_gateway(tmp_path)
    app, window, _source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    channels = _Providers()
    gateway._provider_factory = channels.provider_factory
    session = _session(window)

    class _Failing:
        def decode_at(self, source_time, *, generation, cancelled=None):
            raise MediaError("media_decode_failed", "decode failed")

        def close(self) -> None:
            return

    real_open = admission_module.open_preview_video_session
    monkeypatch.setattr(
        admission_module,
        "open_preview_video_session",
        lambda source, *, cancel_token=None, **_kwargs: _Failing(),
    )
    try:
        preview.wait_for_transport()
        driver.wait_for(
            lambda: preview.has_preview_image()
            and preview.program_duration() == Time.seconds(2),
            description="the committed two-second Program",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        _open_assistant(driver)
        _send_direct_edit(
            driver, "add a short cross dissolve between the two clips"
        )
        driver.wait_for(
            lambda: driver.assistant_candidate_visible()
            and driver.assistant_candidate_texts()[0]
            == "Chat edit (not written)",
            description="the refused Direct edit",
            timeout_ms=_WAIT_MS,
        )
        assert "cannot prove" in driver.assistant_candidate_texts()[2]
        refused = session.observe()
        assert refused.project.timeline.transitions == ()
        assert refused.editing.history.entry_count == 0
        assert refused.state.is_dirty is False
        assert preview.program_duration() == Time.seconds(2)

        # The same message succeeds once current media really proves the cut.
        monkeypatch.setattr(
            admission_module, "open_preview_video_session", real_open
        )
        _send_direct_edit(
            driver, "add a short cross dissolve between the two clips"
        )
        _wait_written(driver)
        driver.wait_for(
            lambda: len(_transitions(window, session)) == 1,
            description="the admitted dissolve",
            timeout_ms=_WAIT_MS,
        )
        written = session.observe()
        assert written.editing.history.entry_count == 1
        assert written.editing.history.next_undo.name == "AI chat edit"
        assert written.state.is_dirty is True
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: len(_transitions(window, session)) == 0,
            description="the undone dissolve",
            timeout_ms=_WAIT_MS,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: len(_transitions(window, session)) == 1,
            description="the redone dissolve",
            timeout_ms=_WAIT_MS,
        )
    finally:
        monkeypatch.setattr(
            admission_module, "open_preview_video_session", real_open
        )
        _dispose_window(window, app)
