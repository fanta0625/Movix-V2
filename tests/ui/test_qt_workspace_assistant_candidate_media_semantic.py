"""Candidate rough cut previewed over real decoded media.

The provider is the only fake here: a scripted gateway returns the rough-cut
JSON. Everything downstream is the production stack - probe/import admission,
Asset observation, Program compile, PyAV decode, compositing and the Program
Monitor - and the media is the real 160x96 ``preview_25fps.mp4`` fixture whose
every frame paints a different colour ramp. A sampled Monitor pixel therefore
identifies the source frame the review is really showing, instead of a status
string.

Pinned here: the candidate picture is the candidate's own source frames at the
candidate's own playhead, playback advances inside the review, Record In/Out
and Clear never touch the formal record range while the review is active, and
leaving the review restores the committed Program and its controls. Offscreen
passing is regression evidence only, not physical GUI/DPI acceptance.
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
    reason="PySide6 and PyAV are required for decoded candidate preview",
)

from movix.app._ai_provider_fakes import FakeChatScript  # noqa: E402
from movix.app.record_range import RecordRange  # noqa: E402
from movix.core import (  # noqa: E402
    ColorInterpretationOrigin,
    ColorMatrix,
    ColorMetadataField,
    ColorPrimaries,
    ColorRange,
    ColorTransfer,
    FrameRate,
    LocalSemanticMediaTarget,
    MediaPathFlavor,
    ProgramCanvas,
    ProgramSettings,
    Project,
    Time,
    VideoColorInterpretation,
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
# The AI-settings and layout-preference fixtures live with the candidate
# semantic module; pytest discovers imported fixtures in this namespace.
from tests.ui.test_qt_workspace_assistant_candidate_semantic import (  # noqa: E402,F401
    _assistant_ai_scope,
    _generate,
    _open_assistant,
    _project_baseline,
    _wait_candidate,
    _workspace_layout_preferences_scope,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_MEDIA_NAME = "preview_25fps.mp4"
_MEDIA_ROOT = _FIXTURES / _MEDIA_NAME
_ASSET_ID = "asset-rough-cut-media"
_STREAM_ID = "stream-rough-cut-media"
_CANVAS = (1_920, 1_080)
# preview_25fps.mp4 is 160x96, so the placement frame-size default fits it at
# 11.25x inside the canvas: columns 60..1859 and rows 0..1079 are picture.
_FIT_SCALE = Fraction(45, 4)
_FIT_LEFT = 60
# Two source pixels clear of the frame-number glyphs and the progress bar.
_REFERENCE_SAMPLES = ((16, 48), (144, 48))
_SAMPLE_ROW = 540
_WAIT_MS = 30_000


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS
        if os.name == "nt"
        else MediaPathFlavor.POSIX
    )


def _project_file(
    directory: Path,
    *,
    cadence_probe_mode: CadenceProbeMode = CadenceProbeMode.FULL_SCAN,
) -> Path:
    """One real imported Asset on an empty Sequence (the candidate target)."""

    media = directory / _MEDIA_NAME
    shutil.copy2(_MEDIA_ROOT, media)
    stat = media.stat()
    probe = probe_local_media(media, cadence_probe_mode=cadence_probe_mode)
    project = Project.create(
        name="Rough cut media",
        sequence_name="Program",
        timeline_name="Main",
        program_settings=ProgramSettings(
            FrameRate(25, 1),
            ProgramCanvas(_CANVAS[0], _CANVAS[1], Fraction(1, 1)),
        ),
        project_id="project-rough-cut-media",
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
    path = directory / "rough-cut-media.movix"
    project.save_json(path)
    return path


def _plan_text() -> str:
    """Two back-to-back segments of the real 2-second fixture."""

    document = {
        "schema": "movix.ai.rough-cut.v1",
        "segments": [
            {
                "asset_id": _ASSET_ID,
                "stream_id": _STREAM_ID,
                "source_in_seconds": "0",
                "source_out_seconds": "1",
                "audio": "silent",
                "note": "first second",
            },
            {
                "asset_id": _ASSET_ID,
                "stream_id": _STREAM_ID,
                "source_in_seconds": "1",
                "source_out_seconds": "2",
                "audio": "silent",
            },
        ],
        "assumptions": [],
        "unsupported": [],
    }
    return (
        "Here is the rough cut.\n\n```json\n"
        + json.dumps(document)
        + "\n```"
    )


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
    # The review must show canonical canvas pixels, not a monitor-scaled proxy
    # of whatever physical screen the suite runs on.
    preview.use_canonical_preview_raster(_CANVAS)
    return application, window, source, driver, preview


def _reference_frame_colors() -> tuple[
    tuple[tuple[int, int, int], tuple[int, int, int]],
    ...,
]:
    """Decode the fixture once and sample the two reference pixels per frame."""

    import av

    colors: list[tuple[tuple[int, int, int], tuple[int, int, int]]] = []
    with av.open(str(_MEDIA_ROOT)) as container:
        for frame in container.decode(container.streams.video[0]):
            rgb = frame.reformat(format="rgb24")
            plane = rgb.planes[0]
            line_size = int(plane.line_size)
            raw = bytes(plane)

            def sample(point: tuple[int, int]) -> tuple[int, int, int]:
                x, y = point
                offset = y * line_size + x * 3
                return (raw[offset], raw[offset + 1], raw[offset + 2])

            colors.append(tuple(sample(point) for point in _REFERENCE_SAMPLES))
    return tuple(colors)


def _monitor_colors(
    preview,
) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Sample the accepted Program frame at the two reference positions."""

    samples: list[tuple[int, int, int]] = []
    for x, _y in _REFERENCE_SAMPLES:
        canvas_x = _FIT_LEFT + round(Fraction(x) * _FIT_SCALE)
        color = preview.displayed_pixel_rgb(canvas_x, _SAMPLE_ROW)
        if color is None:
            raise AssertionError("the Monitor shows no accepted Program frame")
        samples.append(color)
    return (samples[0], samples[1])


def _nearest_frame(
    reference: tuple[
        tuple[tuple[int, int, int], tuple[int, int, int]], ...
    ],
    samples: tuple[tuple[int, int, int], tuple[int, int, int]],
) -> int:
    """The source frame the Monitor's pixels identify, by nearest colour.

    The two decoders (test-side PyAV reference and the product's BT.709 input
    interpretation) can differ by a small constant offset that is the same for
    every frame, so nearest-match is the locale/colour-pipeline independent
    statement "this is frame N of the media".
    """

    def distance(index: int) -> int:
        return sum(
            abs(actual - expected)
            for sample, reference_sample in zip(samples, reference[index])
            for actual, expected in zip(sample, reference_sample)
        )

    return min(range(len(reference)), key=distance)


def _candidate_frame_at(
    driver: WorkspaceDriver,
    preview,
    *,
    program_time: Time,
    source_frame: int,
    reference,
    wait_ms: int = _WAIT_MS,
) -> None:
    """Seek the review and pin the exact source frame the Monitor decodes."""

    preview.seek_to_time(program_time)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == program_time,
        description=f"an accepted candidate frame at {program_time!r}",
        observe=preview.position,
        timeout_ms=wait_ms,
    )
    shown = _nearest_frame(reference, _monitor_colors(preview))
    assert shown == source_frame, (
        f"the Monitor shows source frame {shown} at {program_time!r}, "
        f"expected source frame {source_frame}"
    )


# -- decoded candidate picture --------------------------------------------


def test_candidate_preview_shows_the_candidate_media_frames(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    controller = window._current_runtime().preview_runtime
    before = _project_baseline(window, source)
    reference = _reference_frame_colors()
    try:
        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        real_observation = controller.observe_preview()

        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: controller.candidate_preview_active
            and preview.has_preview_image()
            and preview.program_duration() == Time.seconds(2),
            description="the decoded candidate Program",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        assert controller.candidate_preview_active is True

        # The review really decodes the candidate's own source frames: frame 0
        # and the last frame of the first segment, then the second segment's
        # own source offset instead of the timeline start.
        _candidate_frame_at(
            driver,
            preview,
            program_time=Time.zero(),
            source_frame=0,
            reference=reference,
        )
        _candidate_frame_at(
            driver,
            preview,
            program_time=Time.frames(24, FrameRate(25)),
            source_frame=24,
            reference=reference,
        )
        _candidate_frame_at(
            driver,
            preview,
            program_time=Time.seconds(1),
            source_frame=25,
            reference=reference,
        )
        _candidate_frame_at(
            driver,
            preview,
            program_time=Time.frames(49, FrameRate(25)),
            source_frame=49,
            reference=reference,
        )

        # Playback inside the review advances the review's own position.
        preview.seek_to_time(Time.zero())
        preview.click_play()
        driver.wait_for(
            lambda: preview.position() is not None
            and preview.position() > Time.zero(),
            description="candidate playback to advance",
            observe=preview.position,
            timeout_ms=_WAIT_MS,
        )
        preview.click_pause()
        driver.wait_for(
            lambda: preview.is_playing() is False,
            description="candidate playback to pause",
            timeout_ms=_WAIT_MS,
        )

        # None of that observation touched the committed Project. The panel's
        # own clock is the review's clock while it shows the review, so the
        # "playhead" entry of the baseline is only restored after leaving.
        current = _project_baseline(window, source)
        for key, value in before.items():
            if key == "playhead":
                continue
            assert current[key] == value, key
        # The tab still publishes its real Program position, not the review's.
        assert controller.observe_preview() == real_observation

        # Leaving the review restores the committed (empty) Program.
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: not controller.candidate_preview_active,
            description="the Program Monitor to return to this Project",
            timeout_ms=_WAIT_MS,
        )
        assert preview.has_preview_image() is False
        assert preview.program_duration() == Time.zero()
        assert not preview.stage_state().endswith("-candidate")
        assert controller.observe_preview() == real_observation
        for key, value in before.items():
            assert _project_baseline(window, source)[key] == value, key
    finally:
        _dispose_window(window, app)


# -- formal record range ---------------------------------------------------


def test_record_range_survives_a_candidate_preview(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A review's playhead never becomes this tab's formal record range.

    The review shows another Project's position, so Record In, Record Out and
    Clear must neither move nor clear the real marks. The buttons are disabled
    for honesty, but this also delivers the panel's own production signals
    while the review is active: the execution edge must refuse them on its own,
    not only the disabled affordance.
    """

    gateway, providers, _keys = make_assistant_gateway(tmp_path)
    app, window, source, driver, preview = _open_workspace(
        tmp_path, monkeypatch, gateway=gateway
    )
    controller = window._current_runtime().preview_runtime
    try:
        # One formal record In mark exists before the review starts.
        preview.wait_for_transport()
        preview.click_record_in()
        assert preview.record_range_state() == (Time.zero(), None)
        assert preview.clear_record_enabled() is True
        formal_playhead = preview.timecode_text()
        real_observation = controller.observe_preview()

        _open_assistant(driver)
        providers.use_script(FakeChatScript(deltas=(_plan_text(),)))
        _generate(driver)
        _wait_candidate(driver)
        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: controller.candidate_preview_active
            and preview.program_duration() == Time.seconds(2),
            description="the decoded candidate Program",
            observe=preview.program_duration,
            timeout_ms=_WAIT_MS,
        )
        assert preview.record_in_enabled() is False
        assert preview.record_out_enabled() is False
        assert preview.clear_record_enabled() is False

        # Move the review's own playhead, then deliver the three production
        # record actions at the execution edge.
        preview.seek_to_time(Time.seconds(1))
        driver.wait_for(
            lambda: preview.root.qt_av_frame is not None
            and preview.root.qt_av_frame.request.timeline_time
            == Time.seconds(1),
            description="an accepted candidate frame at 1 s",
            observe=preview.position,
            timeout_ms=_WAIT_MS,
        )
        panel = preview.root
        panel.record_in_requested.emit()
        panel.record_out_requested.emit()
        panel.clear_record_range_requested.emit()
        driver.process_events()

        assert controller.record_range() == RecordRange(Time.zero(), None)
        assert preview.record_range_state() == (Time.zero(), None)
        assert controller.observe_preview() == real_observation

        driver.click_assistant_candidate("preview")
        driver.wait_for(
            lambda: not controller.candidate_preview_active,
            description="the Program Monitor to return to this Project",
            timeout_ms=_WAIT_MS,
        )
        # Leaving the review restores both the marks and their affordances.
        assert controller.record_range() == RecordRange(Time.zero(), None)
        assert preview.record_range_state() == (Time.zero(), None)
        assert preview.record_in_enabled() is True
        assert preview.record_out_enabled() is True
        assert preview.clear_record_enabled() is True
        assert preview.timecode_text() == formal_playhead

        # Normal record operations work again after the review.
        preview.click_clear_record_range()
        assert preview.record_range_state() == (None, None)
        preview.click_record_in()
        assert preview.record_range_state() == (Time.zero(), None)
    finally:
        _dispose_window(window, app)
