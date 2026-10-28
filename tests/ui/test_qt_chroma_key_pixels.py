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


def _open(window: WorkspaceWindow, driver: WorkspaceDriver, project: Path) -> Any:
    window.resize(1_920, 1_080)
    assert window.open_project(project) is not None
    window.show()
    driver.process_events()
    preview = driver.preview()
    timeline = driver.timeline()
    driver.wait_for(
        lambda: timeline.visible_track_count() >= 1,
        description="rendered Timeline tracks to appear",
    )
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame at the fixture canvas",
        timeout_ms=30_000,
    )
    if timeline.root._input_envelope().viewport.horizontal_scale != Fraction(1):
        timeline.root._propose_horizontal_scale(Fraction(1))
        driver.wait_for(
            lambda: timeline.root._input_envelope().viewport.horizontal_scale
            == Fraction(1),
            description="1x Timeline horizontal scale",
        )
    timeline.select_clip(_OVERLAY_CLIP)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="composition frame to appear for the selected Clip",
    )
    preview.seek_to_time(_SAMPLE_TIME)
    driver.wait_for(
        lambda: preview.root.qt_av_frame is not None
        and preview.root.qt_av_frame.request.timeline_time == _SAMPLE_TIME
        and _samples(preview, _POINTS) is not None,
        description="accepted Program frame at the sample time",
        timeout_ms=30_000,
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
    project = _derived_project(tmp_path, name="chroma-key-pixels.movix.json")
    window = WorkspaceWindow()
    driver = WorkspaceDriver(window, application=qt_application)
    try:
        preview = _open(window, driver, project)
        accepted = _samples(preview, _POINTS)
        assert accepted is not None
        assert any(pixel != (0, 0, 0) for pixel in accepted)

        # Add the explicit key through the real Inspector control.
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

        # A maximal tolerance band keys every source pixel out, so the whole
        # sampled display region must become the real program black. That is
        # independent of the fixture content and cannot be produced by an
        # overlay rectangle or a still thumbnail.
        preview.select_effect_row(0)
        driver.wait_for(
            lambda: preview.effect_field_text("movix-effect-key-similarity")
            == "2/5",
            description="the default key tolerance in the exact field",
        )
        preview.set_effect_field("movix-effect-key-similarity", "1")
        driver.wait_for(
            lambda: all(
                max(pixel) <= 16
                for pixel in (_samples(preview, _POINTS) or ())
            ),
            description="the keyed Program frame to be program black",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )

        # Undo restores the real picture: the key is one history transaction.
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _samples(preview, _POINTS) != (
                tuple((0, 0, 0) for _ in _POINTS)
            ),
            description="the unkeyed Program frame after Undo",
            timeout_ms=30_000,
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
        driver.wait_for(
            lambda: all(
                max(pixel) <= 16
                for pixel in (_samples(preview, _POINTS) or ())
            ),
            description="the drafted key band to key the frame out",
            observe=lambda: _samples(preview, _POINTS),
            timeout_ms=30_000,
        )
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

        # Saving persists the accepted key, not a drafted band.
        driver.save_current_project()
        driver.process_events()
        stored = json.loads(Path(project).read_text(encoding="utf-8"))
        effect = stored["timeline"]["tracks"][1]["items"][0]["effects"][0]
        assert effect["kind"] == "chroma_key"
        assert effect["params"]["similarity"] == {
            "numerator": 2,
            "denominator": 5,
        }
    finally:
        _dispose_window(window, qt_application)
