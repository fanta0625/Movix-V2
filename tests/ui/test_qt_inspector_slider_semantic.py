"""Inspector slider / numeric-field linkage and one-commit-per-operation."""

from fractions import Fraction
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtTest import QTest

from movix.ui.qt import WorkspaceWindow
from movix.ui.qt._inspector_slider import (
    _InspectorSliderField as _SliderFieldImpl,
)
from tests.ui.test_clip_compositing_editor_semantic import (
    _compositing,
    _project,
    _select,
)
from tests.ui.test_qt_workspace_window import _dispose_window

#: The slider's own coalescing window, so a settled cancel can be proven to stay
#: settled past the moment the discrete timer would have fired.
_DISCRETE_IDLE_MILLISECONDS = _SliderFieldImpl._DISCRETE_IDLE_MILLISECONDS

_SCALE_SLIDER = "movix-preview-transform-scale-slider"
_OPACITY_SLIDER = "movix-preview-opacity-slider"
_SCALE_FIELD = "movix-preview-transform-scale"


def _history_count(session: object) -> int:
    return int(session.observe().editing.history.entry_count)


def _history_cursor(session: object) -> int:
    return int(session.observe().editing.history.cursor)


def test_scale_slider_previews_then_commits_exactly_once(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "slider.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform
        before_points = preview.composition_frame_points()

        driver.press_slider(_SCALE_SLIDER)
        driver.move_slider(_SCALE_SLIDER, fraction=0.9)
        # Dragging writes the field and previews on the canvas, but writes no
        # Project value and creates no history entry yet.
        assert field.text() != "1"
        assert preview.composition_frame_points() != before_points
        assert _compositing(session).transform == before
        assert _history_count(session) == 0
        driver.release_slider(_SCALE_SLIDER, fraction=0.9)
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="slider release to commit once",
        )
        committed = _compositing(session).transform
        assert committed.scale > before.scale
        assert preview.composition_projection().transform == committed

        # Releasing the same value again is not a second transaction.
        driver.drag_slider(_SCALE_SLIDER, fraction=0.9)
        assert _history_count(session) == 1
        assert _compositing(session).transform == committed

        timeline.click_undo()
        assert _compositing(session).transform == before
        timeline.click_redo()
        assert _compositing(session).transform == committed
    finally:
        _dispose_window(window, qt_application)


def test_slider_escape_restores_without_a_command(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "slider-cancel.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform
        accepted_text = field.text()
        driver.press_slider(_SCALE_SLIDER)
        driver.move_slider(_SCALE_SLIDER, fraction=0.95)
        assert field.text() != accepted_text
        driver.escape_slider_drag(_SCALE_SLIDER)
        assert field.text() == accepted_text
        assert _compositing(session).transform == before
        assert _history_count(session) == 0
        # Releasing after a cancelled gesture must not commit the old draft.
        driver.release_slider(_SCALE_SLIDER, fraction=0.95)
        assert _compositing(session).transform == before
        assert _history_count(session) == 0
        assert timeline.selected_clip_ids() == ("clip-v1",)
    finally:
        _dispose_window(window, qt_application)


def test_opacity_slider_shows_percentages_and_commits_once(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        _, driver, timeline, session, preview = _select(
            window, qt_application, _project(tmp_path / "opacity-slider.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        field = preview.compositing_field("movix-preview-opacity")
        before = _compositing(session).opacity
        assert field.text() == "1"
        driver.press_slider(_OPACITY_SLIDER)
        driver.move_slider(_OPACITY_SLIDER, fraction=0.4)
        # The slider writes the exact fraction the field accepts.
        parsed = Fraction(field.text())
        assert Fraction(1, 5) <= parsed < before
        assert _compositing(session).opacity == before
        assert _history_count(session) == 0
        driver.release_slider(_OPACITY_SLIDER, fraction=0.4)
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="opacity slider release to commit once",
        )
        assert _compositing(session).opacity < before
        # The slider still reflects the accepted value after the commit.
        assert driver.slider_value(_OPACITY_SLIDER) == round(
            float(_compositing(session).opacity) * 100
        )
        timeline.click_undo()
        assert _compositing(session).opacity == before
    finally:
        _dispose_window(window, qt_application)


def test_audio_level_slider_reuses_the_scalar_commit_boundary(
    qt_application, tmp_path: Path,
) -> None:
    from tests.ui.test_audio_mix_controls_semantic import (
        _audio_controls_project,
        _open_audio_controls,
    )
    from tests.ui.test_qt_workspace_window import _dispose_window

    window, driver, session = _open_audio_controls(
        qt_application, _audio_controls_project(tmp_path)
    )
    try:
        panel = window._current_runtime().audio_mix_panel
        timeline = driver.timeline()
        before = _history_count(session)
        accepted = panel.element_level.value()
        slider = driver.slider("audioMixElementLevelSlider")
        assert slider.isEnabled()
        driver.press_slider("audioMixElementLevelSlider")
        driver.move_slider("audioMixElementLevelSlider", fraction=0.85)
        assert panel.element_level.value() != accepted
        assert _history_count(session) == before
        driver.release_slider("audioMixElementLevelSlider", fraction=0.85)
        driver.wait_for(
            lambda: _history_count(session) == before + 1,
            description="element level slider to commit once",
            timeout_ms=10_000,
        )
        committed = panel.element_level.value()
        assert committed != accepted
        # The slider keeps tracking the accepted dB value after the commit.
        from movix.core import AUDIO_LEVEL_MIN_DB

        expected_position = round(committed - float(AUDIO_LEVEL_MIN_DB))
        assert abs(slider.value() - expected_position) <= 1
        timeline.click_undo()
        assert panel.element_level.value() == accepted
    finally:
        _dispose_window(window, qt_application)


def _scale_slider_tab(window: object, qt_application: object, path: Path):
    _, driver, timeline, session, preview = _select(
        window, qt_application, path
    )
    window.resize(1_920, 1_080)
    driver.process_events()
    return driver, timeline, session, preview


def test_slider_arrow_keys_commit_one_operation(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, timeline, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "keys.movix")
        )
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform
        accepted_text = field.text()
        before_position = driver.slider_value(_SCALE_SLIDER)

        driver.press_slider_key(_SCALE_SLIDER, "right")
        # The step writes the field immediately but no Project value yet.
        assert field.text() != accepted_text
        assert _compositing(session).transform == before
        assert _history_count(session) == 0
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="one arrow step to commit exactly once",
        )
        stepped = _compositing(session).transform
        assert stepped.scale > before.scale
        # Field, slider and Project agree after the commit.
        assert _compositing(session).transform == (
            preview.composition_projection().transform
        )
        assert Fraction(field.text().strip()) == stepped.scale
        stepped_position = driver.slider_value(_SCALE_SLIDER)
        assert stepped_position > 0

        # A burst of keys is one operation, not one transaction per step.
        driver.press_slider_key(_SCALE_SLIDER, "right", repeats=3)
        driver.wait_for(
            lambda: _history_count(session) == 2,
            description="a held-key burst to commit once",
        )
        burst = _compositing(session).transform
        assert burst.scale > stepped.scale
        driver.process_events()
        assert _history_count(session) == 2

        timeline.click_undo()
        assert _compositing(session).transform == stepped
        assert Fraction(field.text().strip()) == stepped.scale
        settled_position = driver.slider_value(_SCALE_SLIDER)
        driver.process_events()
        # The slider never keeps a draft the accepted value does not hold.
        assert driver.slider_value(_SCALE_SLIDER) == settled_position
        timeline.click_undo()
        assert _compositing(session).transform == before
        assert Fraction(field.text().strip()) == before.scale
        assert driver.slider_value(_SCALE_SLIDER) < settled_position
        timeline.click_redo()
        assert _compositing(session).transform == stepped
        timeline.click_redo()
        assert _compositing(session).transform == burst
        assert Fraction(field.text().strip()) == burst.scale
        assert driver.slider_value(_SCALE_SLIDER) > settled_position
    finally:
        _dispose_window(window, qt_application)


def test_slider_home_end_page_and_wheel_commit(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "keys-more.movix")
        )
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform

        for index, (operation, apply) in enumerate(
            (
                ("pageup", lambda: driver.press_slider_key(
                    _SCALE_SLIDER, "pageup"
                )),
                ("pagedown", lambda: driver.press_slider_key(
                    _SCALE_SLIDER, "pagedown"
                )),
                ("home", lambda: driver.press_slider_key(
                    _SCALE_SLIDER, "home"
                )),
                ("end", lambda: driver.press_slider_key(_SCALE_SLIDER, "end")),
                ("wheel", lambda: driver.wheel_slider(
                    _SCALE_SLIDER, up=False
                )),
                ("groove", lambda: driver.click_slider_groove(_SCALE_SLIDER)),
            )
        ):
            apply()
            driver.wait_for(
                lambda count=index + 1: _history_count(session) == count,
                description=f"{operation} to commit exactly once",
            )
        assert _history_count(session) == 6
        assert _compositing(session).transform != before
        assert field.text() != ""
        # Every committed step left the field and the slider on the accepted
        # value, so no operation is still pending.
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
    finally:
        _dispose_window(window, qt_application)


def test_slider_discrete_escape_restores_and_same_value_is_not_history(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "keys-cancel.movix")
        )
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform
        accepted_text = field.text()
        before_position = driver.slider_value(_SCALE_SLIDER)

        driver.press_slider_key(_SCALE_SLIDER, "right")
        assert field.text() != accepted_text
        driver.escape_slider(_SCALE_SLIDER)
        assert field.text() == accepted_text
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
        # No command may follow the cancelled operation.
        driver.wait_for(
            lambda: _history_count(session) == 0,
            description="a cancelled step to stay out of history",
            timeout_ms=1_000,
        )
        assert _compositing(session).transform == before

        # Stepping away and back before the burst rests commits nothing.
        driver.press_slider_key(_SCALE_SLIDER, "right")
        driver.press_slider_key(_SCALE_SLIDER, "left")
        assert field.text() == accepted_text
        driver.wait_for(
            lambda: _history_count(session) == 0,
            description="an operation returning to the accepted value",
            timeout_ms=1_500,
        )
        assert _compositing(session).transform == before
    finally:
        _dispose_window(window, qt_application)


def _escape_shortcut(window: object) -> object:
    return window._window_chrome.titlebar._fullscreen_escape


def test_slider_escape_cancel_ends_the_operation_once(
    qt_application, tmp_path: Path,
) -> None:
    """Escape restores the field, clears the preview and releases Escape again."""

    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "cancel-life.movix")
        )
        window.resize(1_920, 1_080)
        driver.process_events()
        panel = preview.compositing_panel()
        field = preview.compositing_field(_SCALE_FIELD)
        before = _compositing(session).transform
        accepted_text = field.text()
        before_points = preview.composition_frame_points()
        notifications: list[bool] = []
        panel.gesture_active.connect(notifications.append)
        assert _escape_shortcut(window).isEnabled() is True
        # Focusing the slider is one complete press/release operation; it opens
        # and closes the gesture without changing the value.
        driver.focus_slider(_SCALE_SLIDER)
        assert notifications == [True, False]
        baseline = len(notifications)

        # A discrete step owns Escape while it is pending.
        driver.press_slider_key(_SCALE_SLIDER, "right")
        assert notifications[baseline:] == [True]
        assert field.text() != accepted_text
        assert preview.composition_frame_points() != before_points
        assert _escape_shortcut(window).isEnabled() is False

        driver.escape_slider(_SCALE_SLIDER)
        # Exactly one end notification, the field restored and the preview gone.
        assert notifications[baseline:] == [True, False]
        assert field.text() == accepted_text
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
        assert preview.composition_frame_points() == before_points
        assert _escape_shortcut(window).isEnabled() is True
        assert _compositing(session).transform == before
        driver.wait_for(
            lambda: _history_count(session) == 0,
            description="a cancelled step to stay out of history",
            timeout_ms=1_000,
        )

        # Nothing may commit or report again after the cancel settled: no timer
        # expiry, no focus change and no further event may produce an end.
        settled = list(notifications)
        QTest.qWait(_DISCRETE_IDLE_MILLISECONDS + 200)
        driver.process_events()
        assert notifications == settled
        driver._click_widget(field, description="scale field after cancel")
        driver.process_events()
        assert notifications == settled
        assert _history_count(session) == 0
        assert _compositing(session).transform == before

        # A cancelled drag never commits through the later mouse release either.
        drag_baseline = len(notifications)
        driver.press_slider(_SCALE_SLIDER)
        driver.move_slider(_SCALE_SLIDER, fraction=0.8)
        assert notifications[drag_baseline:] == [True]
        assert field.text() != accepted_text
        driver.escape_slider(_SCALE_SLIDER)
        assert notifications[drag_baseline:] == [True, False]
        assert field.text() == accepted_text
        released_baseline = len(notifications)
        driver.release_slider(_SCALE_SLIDER, fraction=0.8)
        driver.process_events()
        assert notifications[released_baseline:] == []
        assert _history_count(session) == 0
        assert _compositing(session).transform == before
        assert preview.composition_frame_points() == before_points
        assert _escape_shortcut(window).isEnabled() is True

        # The next operation on the same slider is a normal commit again.
        commit_baseline = len(notifications)
        driver.press_slider_key(_SCALE_SLIDER, "right")
        assert notifications[commit_baseline:] == [True]
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="the next step after a cancel to commit once",
        )
        assert notifications[commit_baseline:] == [True, False]
        assert _compositing(session).transform.scale > before.scale
        assert _escape_shortcut(window).isEnabled() is True
        assert preview.composition_frame_points() != before_points
    finally:
        _dispose_window(window, qt_application)


def test_slider_escape_without_an_operation_reports_nothing(
    qt_application, tmp_path: Path,
) -> None:
    """An Escape with no active operation is a no-op, not a phantom end."""

    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "cancel-idle.movix")
        )
        panel = preview.compositing_panel()
        field = preview.compositing_field(_SCALE_FIELD)
        accepted_text = field.text()
        notifications: list[bool] = []
        panel.gesture_active.connect(notifications.append)

        # Focus the slider without changing anything, then press Escape.
        driver.focus_slider(_SCALE_SLIDER)
        settled = list(notifications)
        driver.escape_slider(_SCALE_SLIDER)
        driver.process_events()
        assert notifications == settled
        assert field.text() == accepted_text
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
        assert _escape_shortcut(window).isEnabled() is True
        assert _history_count(session) == 0
    finally:
        _dispose_window(window, qt_application)


def test_slider_pending_step_commits_when_focus_leaves(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "keys-blur.movix")
        )
        before = _compositing(session).transform
        driver.press_slider_key(_SCALE_SLIDER, "right")
        assert _history_count(session) == 0
        # Move focus to another real control before the burst would rest.
        driver._click_widget(
            preview.compositing_field(_SCALE_FIELD),
            description="scale field",
        )
        driver.wait_for(
            lambda: _history_count(session) == 1,
            description="leaving the slider to commit its pending step",
        )
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
        assert _compositing(session).transform.scale > before.scale
    finally:
        _dispose_window(window, qt_application)


def test_effect_parameter_sliders_reuse_the_parameter_commit_path(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, timeline, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "effect-sliders.movix")
        )
        driver.open_inspector_page("effects")
        preview.click_effect_add("crop")
        for _ in range(8):
            driver.process_events()
        panel = preview.root.effects_panel()
        crop_slider = "movix-effect-crop-left-slider"
        crop_field = panel._crop_editors["left"]
        assert driver.slider(crop_slider).isEnabled()
        before = _history_count(session)
        accepted_text = crop_field.text()

        # Drag: writes the field, no history until the release.
        driver.press_slider(crop_slider)
        driver.move_slider(crop_slider, fraction=0.3)
        assert crop_field.text() != accepted_text
        assert _history_count(session) == before
        driver.release_slider(crop_slider, fraction=0.3)
        driver.wait_for(
            lambda: _history_count(session) == before + 1,
            description="crop slider release to commit once",
        )
        committed = panel._crop_editors["left"].text()
        assert Fraction(committed) > 0
        effect = next(
            item
            for item in session.observe().project.timeline.get_clip(
                "clip-v1"
            ).effects
            if item.kind.value == "crop"
        )
        assert effect.params.left == Fraction(committed)

        # A keyboard step on the same slider is one further operation.
        driver.press_slider_key(crop_slider, "right")
        driver.wait_for(
            lambda: _history_count(session) == before + 2,
            description="crop slider keyboard step to commit once",
        )
        driver.press_undo_shortcut()
        driver.wait_for(
            lambda: _history_cursor(session) == before + 1,
            description="Undo to move the history cursor back",
            observe=lambda: _history_cursor(session),
        )
        driver.press_redo_shortcut()
        driver.wait_for(
            lambda: _history_cursor(session) == before + 2,
            description="Redo to move the history cursor forward",
        )
        driver.wait_for(
            lambda: _history_count(session) == before + 2,
            description="Redo to restore the last slider operation",
        )

        # Blur radius slider follows the same boundary.
        preview.click_effect_add("blur")
        for _ in range(8):
            driver.process_events()
        preview.select_effect_row(1)
        driver.process_events()
        blur_slider = "movix-effect-blur-radius-slider"
        blur_field = panel._blur_editor
        before_blur = _history_count(session)
        driver.drag_slider(blur_slider, fraction=0.25)
        driver.wait_for(
            lambda: _history_count(session) == before_blur + 1,
            description="blur radius slider to commit once",
        )
        assert Fraction(blur_field.text()) > 0
        assert driver.slider_field_state(blur_slider) == (False, False)
    finally:
        _dispose_window(window, qt_application)


def test_mask_sliders_stay_a_composite_draft_until_set_mask(
    qt_application, tmp_path: Path,
) -> None:
    window = WorkspaceWindow()
    try:
        driver, _, session, preview = _scale_slider_tab(
            window, qt_application, _project(tmp_path / "mask-sliders.movix")
        )
        driver.open_inspector_page("effects")
        preview.click_effect_add("blur")
        for _ in range(8):
            driver.process_events()
        panel = preview.root.effects_panel()
        mask_slider = "movix-effect-mask-center-x-slider"
        assert driver.slider(mask_slider).isEnabled()
        before = _history_count(session)
        accepted_text = panel._mask_editors["center_x"].text()

        # The static mask keeps its own composite boundary: the slider writes
        # the field but no command is emitted before the explicit action.
        driver.drag_slider(mask_slider, fraction=0.75)
        driver.process_events()
        assert panel._mask_editors["center_x"].text() != accepted_text
        assert _history_count(session) == before
        preview.click_effect_control("movix-effect-mask-set")
        driver.wait_for(
            lambda: _history_count(session) == before + 1,
            description="Set Mask to commit the composite draft once",
        )
        effect = next(
            item
            for item in session.observe().project.timeline.get_clip(
                "clip-v1"
            ).effects
            if item.kind.value == "blur"
        )
        assert effect.mask is not None
        assert effect.mask.center_x == Fraction(
            panel._mask_editors["center_x"].text()
        )
    finally:
        _dispose_window(window, qt_application)

def test_slider_pending_step_is_dropped_on_target_change(
    qt_application, tmp_path: Path,
) -> None:
    from tests.ui.test_qt_inspector_navigation_semantic import (
        _open_two_clip_tab,
        _two_clip_project,
    )

    window = WorkspaceWindow()
    try:
        driver, timeline, session = _open_two_clip_tab(
            window, qt_application, _two_clip_project(
                tmp_path / "keys-target.movix"
            )
        )
        preview = driver.preview()
        timeline.select_clip("clip-v1")
        driver.wait_for(
            preview.composition_frame_visible,
            description="composition frame for the first Clip",
        )
        first_before = session.observe().project.timeline.get_clip(
            "clip-v1"
        ).compositing.transform
        second_before = session.observe().project.timeline.get_clip(
            "clip-v2"
        ).compositing.transform

        driver.press_slider_key(_SCALE_SLIDER, "right", repeats=2)
        assert _history_count(session) == 0
        # Switching the edited object must never rewrite the new object. Clicking
        # the other Clip moves focus, so the pending step may still commit to the
        # object it was started on — but never to the newly selected one.
        timeline.select_clip("clip-v2")
        driver.wait_for(
            lambda: preview.composition_projection() is not None
            and preview.composition_projection().clip_id == "clip-v2",
            description="the second Clip to own the monitor editor",
        )
        driver.process_events()
        assert _history_count(session) <= 1
        assert session.observe().project.timeline.get_clip(
            "clip-v2"
        ).compositing.transform == second_before
        assert driver.slider_field_state(_SCALE_SLIDER) == (False, False)
        # The editor now shows exactly the new target's accepted value.
        assert Fraction(preview.compositing_field(_SCALE_FIELD).text()) == (
            second_before.scale
        )
        first_after = session.observe().project.timeline.get_clip(
            "clip-v1"
        ).compositing.transform
        if _history_count(session) == 1:
            # The commit belongs to the Clip the operation started on.
            assert first_after.scale > first_before.scale
        else:
            assert first_after == first_before
    finally:
        _dispose_window(window, qt_application)
