"""The real Preview path executes the explicit chroma key of the effect stack.

FXK-UC-004 requires a real keyed picture in the formal Workspace Program
Monitor, not an overlay ghost: the shared native compositor produces the frame
and the accepted ``QImage`` must change. These tests drive the real Inspector
controls of the formal Workspace and assert on that accepted frame.

Offscreen passing is regression evidence only, not physical GUI/DPI acceptance.
"""

from __future__ import annotations

from fractions import Fraction
import importlib.util
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required for Preview pixels",
)

from movix.app.playback import VisualStatus  # noqa: E402
from movix.core import ClipEffectKind  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _OVERLAY_CLIP,
    _SAMPLE_TIME,
    _derived_project,
    _samples,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

# Inside the 160x96 fixture display rectangle of the 1920x1080 canvas.
_POINTS = ((890, 540), (900, 540), (1_020, 540), (960, 540))
_PROGRAM_BLACK = tuple((0, 0, 0) for _ in _POINTS)


def _program_state(preview: Any) -> Any:
    state = preview.root.av_state
    assert state is not None, "Preview has no published A/V state"
    return state


def _displayed_effects(preview: Any) -> tuple:
    """The enabled effect stack the shown Program frame was composed with."""

    frame = preview.root.qt_av_frame
    assert frame is not None and frame.image is not None
    layer = next(
        item for item in frame.request.layers if item.clip_id == _OVERLAY_CLIP
    )
    return layer.effects


def _assert_current_accepted_frame(
    preview: Any,
    window: WorkspaceWindow,
) -> None:
    """The displayed pixels are the accepted state's own Program raster.

    The panel may retain an older picture while a newer demand is in flight, so
    every pixel assertion must first prove the displayed frame is the accepted
    ``AVPreviewFrame`` of the current generation and that it was composed with
    the committed effect stack. A late frame from an older generation, or a
    picture composed from uncommitted parameters, fails here.
    """

    state = _program_state(preview)
    frame = preview.root.qt_av_frame
    assert state.visual_status is VisualStatus.FRAME
    assert state.frame is not None
    assert frame is not None and frame.image is not None
    assert frame.frame == state.frame
    assert frame.frame.generation == state.generation
    assert frame.request.generation == state.generation
    assert frame.request.timeline_time == _SAMPLE_TIME
    expected = tuple(
        effect
        for effect in _clip_effects(window)
        if effect.enabled
    )
    assert _displayed_effects(preview) == expected


def _wait_for_pixels(
    driver: WorkspaceDriver,
    preview: Any,
    window: WorkspaceWindow,
    expected: tuple,
    *,
    description: str,
) -> None:
    """Wait for one exact picture and prove it belongs to the accepted state."""

    driver.wait_for(
        lambda: _samples(preview, _POINTS) == expected,
        description=description,
        observe=lambda: _samples(preview, _POINTS),
        timeout_ms=30_000,
    )
    _assert_current_accepted_frame(preview, window)


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path) -> Any:
    """Open the fixture and show the accepted Program frame of the sample time.

    The single-layer fixture has a Timeline gap at zero, so the accepted
    picture is demanded at ``_SAMPLE_TIME`` after the Timeline selection, not at
    the opening position.
    """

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
    timeline.select_clip(_OVERLAY_CLIP)
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080)
        and preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME
        and _samples(preview, _POINTS) is not None,
        description="accepted Program frame at the sample time",
        timeout_ms=30_000,
    )
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame to appear for the selected Clip",
    )
    return preview


def _clip_effects(window: WorkspaceWindow) -> tuple:
    runtime = window._current_runtime()
    session = window.workspace.get_project_session(
        tab_id=runtime.tab_id, session_id=runtime.session_id,
    )
    return session.observe().project.timeline.get_clip(_OVERLAY_CLIP).effects


def test_keyed_pixels_replace_the_accepted_program_frame(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Every accepted key state shows its own program pixels, never an old one.

    The fixture keeps a single video layer, so a maximal similarity band keys
    the whole picture out and the accepted Program frame must be the canvas
    itself (program black). That is content independent: it cannot be produced
    by an overlay rectangle, a still thumbnail or a retained frame.

    Each step drives a real Inspector control and then asserts the exact
    picture *and* that it belongs to the accepted state of the current
    generation with the committed effect stack, so a late frame from an older
    generation or a picture composed from an uncommitted value is rejected.
    """

    project = _derived_project(
        tmp_path, name="chroma-key-pixels.movix.json", overlay_only=True
    )
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        accepted = _samples(preview, _POINTS)
        assert accepted is not None
        assert any(pixel != (0, 0, 0) for pixel in accepted)
        _assert_current_accepted_frame(preview, window)

        # Add the explicit key through the real Inspector control. The default
        # tolerance (2/5) plus feather does not reach these pixels, so the
        # recomposed frame is byte-identical to the unkeyed picture.
        driver.open_inspector_page("video")
        preview.click_effect_add(ClipEffectKind.CHROMA_KEY.value)
        driver.wait_for(
            lambda: len(_clip_effects(window)) == 1,
            description="one committed chroma key entry",
        )
        driver.wait_for(
            lambda: preview.effect_row_count() == 1,
            description="the key entry in the effect stack list",
        )
        preview.select_effect_row(0)
        driver.wait_for(
            lambda: preview.effect_field_text("movix-effect-key-similarity")
            == "2/5",
            description="the default key tolerance in the exact field",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the accepted picture under the default key band",
        )

        # A maximal tolerance band keys every source pixel out.
        preview.set_effect_field("movix-effect-key-similarity", "1")
        _wait_for_pixels(
            driver,
            preview,
            window,
            _PROGRAM_BLACK,
            description="the keyed Program frame to be program black",
        )

        # Consecutive parameter edits keep replacing the accepted picture.
        preview.set_effect_field("movix-effect-key-similarity", "0")
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the unkeyed picture after narrowing the band to zero",
        )
        preview.set_effect_field("movix-effect-key-similarity", "1")
        _wait_for_pixels(
            driver,
            preview,
            window,
            _PROGRAM_BLACK,
            description="the keyed picture after widening the band again",
        )

        # Disable/enable is one transaction each and refreshes both ways.
        preview.click_effect_control("movix-effect-enabled")
        driver.wait_for(
            lambda: not _clip_effects(window)[0].enabled,
            description="the key entry to be disabled by the checkbox",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the unkeyed picture after disabling the key",
        )
        preview.click_effect_control("movix-effect-enabled")
        driver.wait_for(
            lambda: _clip_effects(window)[0].enabled,
            description="the key entry to be enabled by the checkbox",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            _PROGRAM_BLACK,
            description="the keyed picture after enabling the key again",
        )

        # Undo restores the real picture, Redo restores the keyed one.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: not _clip_effects(window)[0].enabled,
            description="the disabled key entry after Undo",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the unkeyed Program frame after Undo",
        )
        driver.press_redo_shortcut()
        driver.wait_for(
            lambda: _clip_effects(window)[0].enabled,
            description="the re-enabled key entry after Redo",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            _PROGRAM_BLACK,
            description="the keyed Program frame after Redo",
        )

        # Three more Undos walk back through the enable toggle and the
        # parameter edits: disabled key, re-enabled maximal band, and finally
        # the narrowed band that keys nothing.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: not _clip_effects(window)[0].enabled,
            description="the disabled key entry after another Undo",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the unkeyed picture after undoing the enable toggle",
        )
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _clip_effects(window)[0].enabled
            and _clip_effects(window)[0].params.similarity == 1,
            description="the re-enabled maximal band after another Undo",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            _PROGRAM_BLACK,
            description="the keyed picture after undoing to the maximal band",
        )
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _clip_effects(window)[0].params.similarity == 0,
            description="the narrowed key band after another Undo",
        )
        _wait_for_pixels(
            driver,
            preview,
            window,
            accepted,
            description="the unkeyed picture after undoing to the narrow band",
        )
    finally:
        _dispose_window(window, qt_application)


def test_key_defaults_match_the_core_contract_in_the_inspector(
    qt_application: object,
    tmp_path: Path,
) -> None:
    project = _derived_project(tmp_path, name="chroma-key-fields.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        driver.open_inspector_page("video")
        preview.click_effect_add(ClipEffectKind.CHROMA_KEY.value)
        driver.wait_for(
            lambda: len(_clip_effects(window)) == 1,
            description="one committed chroma key entry",
        )
        preview.select_effect_row(0)
        driver.wait_for(
            lambda: preview.effect_field_text("movix-effect-key-green") == "1",
            description="the default green key color in the exact field",
        )
        assert preview.effect_field_text("movix-effect-key-red") == "0"
        assert preview.effect_field_text("movix-effect-key-blue") == "0"
        assert preview.effect_field_text("movix-effect-key-feather") == "1/10"
        from PySide6.QtWidgets import QLineEdit, QComboBox

        panel = preview.root.effects_panel()
        assert panel.findChild(QLineEdit, "movix-effect-key-red").isVisible()
        # The other effect parameter rows are hidden for a key entry.
        assert not panel.findChild(
            QLineEdit, "movix-effect-blur-radius"
        ).isVisible()
        assert not panel.findChild(
            QLineEdit, "movix-effect-sharpen-amount"
        ).isVisible()
        # The static mask belongs to blur/sharpen only.
        assert not panel.findChild(
            QComboBox, "movix-effect-mask-shape"
        ).isEnabled()
        # An out-of-range key can never reach the Project.
        preview.set_effect_field("movix-effect-key-similarity", "3/2")
        driver.process_events()
        effect = _clip_effects(window)[0]
        assert effect.params.similarity == Fraction(2, 5)
    finally:
        _dispose_window(window, qt_application)


def test_key_intensity_draft_is_monitor_only_and_escape_restores(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """PM-UC-001 draft semantics apply to the key tolerance band.

    Dragging the similarity slider repaints the accepted Program frame before
    any commit, the Project/history stay untouched, Escape restores the
    accepted picture, and a release commits exactly one transaction.
    """

    import json

    from movix.core import create_project_semantic_snapshot

    project = _derived_project(tmp_path, name="chroma-key-draft.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    slider = "movix-effect-key-similarity-slider"
    try:
        preview = _open(window, driver, project)
        driver.open_inspector_page("video")
        preview.click_effect_add(ClipEffectKind.CHROMA_KEY.value)
        driver.wait_for(
            lambda: len(_clip_effects(window)) == 1,
            description="one committed chroma key entry",
        )
        preview.select_effect_row(0)
        driver.wait_for(
            lambda: preview.effect_field_text("movix-effect-key-similarity")
            == "2/5",
            description="the accepted key tolerance",
        )
        runtime = window._current_runtime()
        session = window.workspace.get_project_session(
            tab_id=runtime.tab_id, session_id=runtime.session_id,
        )
        before = session.observe()
        snapshot = create_project_semantic_snapshot(before.project)
        accepted = _samples(preview, _POINTS)
        assert accepted is not None

        driver.press_slider(slider)
        driver.move_slider(slider, fraction=1.0)
        # The drafted band reaches the shared compositor as an uncommitted
        # value: the displayed frame is real Program pixels of the drafted key
        # (the upper layer keyed out, the lower layer visible). Waiting on a
        # non-empty frame keeps the assertion meaningful instead of vacuously
        # true while the Preview has no picture at all.
        driver.wait_for(
            lambda: _samples(preview, _POINTS) not in (None, accepted)
            and _displayed_effects(preview)
            and _displayed_effects(preview)[0].params.similarity == 1,
            description="the drafted key band to repaint the Program frame",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        drafted = _samples(preview, _POINTS)
        assert drafted is not None
        assert drafted != accepted
        # The draft is monitor state only.
        after = session.observe()
        assert create_project_semantic_snapshot(after.project) == snapshot
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count
        )
        assert after.state.is_dirty == before.state.is_dirty

        driver.escape_slider_drag(slider)
        driver.wait_for(
            lambda: _samples(preview, _POINTS) == accepted,
            description="the accepted keyed frame to come back",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
        assert len(_clip_effects(window)) == 1
        assert (
            _clip_effects(window)[0].params.similarity == Fraction(2, 5)
        )

        # Committing the very same value must present the very same picture the
        # draft already showed: the monitor draft is the accepted Program
        # result of that value, not a second rendering route.
        preview.set_effect_field("movix-effect-key-similarity", "1")
        _wait_for_pixels(
            driver,
            preview,
            window,
            drafted,
            description="the committed band to match the drafted picture",
        )
        assert _clip_effects(window)[0].params.similarity == 1

        # Saving persists the accepted key, not a drafted band.
        driver.save_current_project()
        driver.process_events()
        stored = json.loads(Path(project).read_text(encoding="utf-8"))
        effect = stored["timeline"]["tracks"][1]["items"][0]["effects"][0]
        assert effect["kind"] == "chroma_key"
        assert effect["params"]["similarity"] == {
            "numerator": 1,
            "denominator": 1,
        }
    finally:
        _dispose_window(window, qt_application)
