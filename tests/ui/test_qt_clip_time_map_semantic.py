"""Real Workspace Clip speed / freeze control semantics.

Owner: ``movix.ui.qt``. These tests drive the real Inspector time-map section
(the collapsed "Speed / Freeze" entry), assert the predicted program duration
and source range before commit, and verify every observable result through the
real Router -> editing -> history path. Locked tracks, illegal values, the
same-value no-op, Undo/Redo, Save/Reopen and the zh_CN catalogue are covered
here; pixel/audio evidence lives with the Preview and Export backend tests.
"""

from __future__ import annotations

import importlib.util
import json
from fractions import Fraction
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    not (
        importlib.util.find_spec("PySide6") is not None
        and importlib.util.find_spec("av") is not None
        and importlib.util.find_spec("movix._native") is not None
    ),
    reason="PySide6, PyAV, and the native media module are required",
)

from movix.core import FrameRate, Time  # noqa: E402
from movix.ui.qt import WorkspaceWindow  # noqa: E402
from tests.ui.support.semantic import WorkspaceDriver  # noqa: E402
from tests.ui.test_qt_monitor_draft_pixels import (  # noqa: E402
    _OVERLAY_CLIP,
    _derived_project,
    _frame_raw,
    _open,
    _samples,
)
from tests.ui.test_qt_workspace_window import _dispose_window  # noqa: E402

_EDIT_RATE = FrameRate(25)
_BASE_CLIP = "clip-base"


def _click(application: object, widget: object) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    application.processEvents()


def _expand_time_section(application: object, driver: WorkspaceDriver):
    from PySide6.QtWidgets import QPushButton

    toggle = driver.find_child(
        QPushButton,
        "movix-preview-time-toggle",
        semantic="the Clip speed / freeze entry",
    )
    if not toggle.isChecked():
        _click(application, toggle)
    return toggle


def _type_and_apply(application: object, driver: WorkspaceDriver, text: str):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QLineEdit, QPushButton

    field = driver.find_child(
        QLineEdit,
        "movix-preview-clip-speed",
        semantic="the Clip speed field",
    )
    button = driver.find_child(
        QPushButton,
        "movix-preview-clip-speed-apply",
        semantic="the Clip speed apply button",
    )
    field.setFocus()
    application.processEvents()
    field.selectAll()
    QTest.keyClicks(field, text)
    QTest.keyClick(field, Qt.Key.Key_Return)
    application.processEvents()
    if button.isEnabled():
        _click(application, button)


def _select_base(driver: WorkspaceDriver, application: object) -> None:
    """Select the long base Clip so the time section targets it."""

    preview = driver.preview()
    preview.use_canonical_preview_raster()
    driver.timeline().select_clip(_BASE_CLIP)
    driver.wait_for(
        lambda: preview.composition_projection() is not None
        and preview.composition_projection().clip_id == _BASE_CLIP,
        description="the base Clip compositing projection",
        observe=lambda: getattr(preview.composition_projection(), "clip_id", None),
        timeout_ms=30_000,
    )
    application.processEvents()


def _speed_field(driver: WorkspaceDriver):
    from PySide6.QtWidgets import QLineEdit

    return driver.find_child(
        QLineEdit, "movix-preview-clip-speed", semantic="the Clip speed field"
    )


def _preview_label(driver: WorkspaceDriver):
    from PySide6.QtWidgets import QLabel

    return driver.find_child(
        QLabel, "movix-preview-time-preview", semantic="the timing preview"
    )


def _feedback_label(driver: WorkspaceDriver):
    from PySide6.QtWidgets import QLabel

    return driver.find_child(
        QLabel, "movix-preview-time-feedback", semantic="the time-map feedback"
    )


def _type_speed(
    application: object,
    driver: WorkspaceDriver,
    text: str,
    *,
    commit: str | None = None,
) -> None:
    """Type into the real speed field and optionally finish the edit."""

    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    field = _speed_field(driver)
    field.setFocus()
    application.processEvents()
    field.selectAll()
    QTest.keyClicks(field, text)
    application.processEvents()
    if commit == "enter":
        QTest.keyClick(field, Qt.Key.Key_Return)
    elif commit == "tab":
        QTest.keyClick(field, Qt.Key.Key_Tab)
    elif commit == "escape":
        QTest.keyClick(field, Qt.Key.Key_Escape)
    application.processEvents()


def _apply_speed(application: object, driver: WorkspaceDriver) -> None:
    from PySide6.QtWidgets import QPushButton

    _click(
        application,
        driver.find_child(
            QPushButton,
            "movix-preview-clip-speed-apply",
            semantic="the Clip speed apply button",
        ),
    )


def _clip(session: object, clip_id: str = _BASE_CLIP):
    return session.observe().project.timeline.get_clip(clip_id)


def _session(window: object):
    state = window.workspace.observe()
    tab = next(item for item in state.tabs if item.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id, session_id=tab.session_id
    )


def test_speed_section_previews_commits_and_round_trips(
    qt_application: object, tmp_path: Path
) -> None:
    path = _derived_project(tmp_path, name="time_map_ui.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        before = session.observe()
        assert _clip(session).speed == 1
        assert _clip(session).timeline_range.duration == Time.frames(40, _EDIT_RATE)

        _expand_time_section(qt_application, driver)
        from PySide6.QtWidgets import QLabel, QLineEdit

        field = driver.find_child(
            QLineEdit, "movix-preview-clip-speed", semantic="speed field"
        )
        assert field.isVisible()
        assert field.text() == "1"
        preview_text = driver.find_child(
            QLabel, "movix-preview-time-preview", semantic="timing preview"
        ).text()
        assert "40f" in preview_text
        assert "00:01.600" in preview_text

        # 40 source frames at 2x -> 20 program frames, retained source kept.
        _type_and_apply(qt_application, driver, "2.00")
        driver.wait_for(
            lambda: _clip(session).speed == 2,
            description="the Clip speed to commit at 2x",
            observe=lambda: _clip(session).speed,
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        assert after.state.is_dirty
        speed_clip = _clip(session)
        assert speed_clip.timeline_range.duration == Time.frames(20, _EDIT_RATE)
        assert speed_clip.video_elements[0].source_range.duration == Time.frames(
            40, _EDIT_RATE
        )
        preview_text = driver.find_child(
            QLabel, "movix-preview-time-preview", semantic="timing preview"
        ).text()
        assert "20f" in preview_text

        # Submitting the accepted value again is an unchanged submission.
        _type_and_apply(qt_application, driver, "2.00")
        assert session.observe().editing == after.editing

        # An illegal value is refused, restored in the field and explained.
        _type_and_apply(qt_application, driver, "0")
        assert session.observe().editing == after.editing
        assert field.text() == "2"
        feedback = driver.find_child(
            QLabel, "movix-preview-time-feedback", semantic="time-map feedback"
        )
        assert feedback.isVisible()
        assert "0.10" in feedback.text()

        # 1x restores the untouched source window and program duration.
        from PySide6.QtWidgets import QPushButton

        reset = driver.find_child(
            QPushButton,
            "movix-preview-clip-speed-reset",
            semantic="the restore 1x button",
        )
        _click(qt_application, reset)
        driver.wait_for(
            lambda: _clip(session).speed == 1,
            description="the Clip to return to 1x",
            observe=lambda: _clip(session).speed,
        )
        restored = _clip(session)
        assert restored.time_map is None
        assert restored.timeline_range.duration == Time.frames(40, _EDIT_RATE)

        # Undo/Redo replay the two committed speeds.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clip(session).speed == 2,
            description="Undo to return to 2x",
            observe=lambda: _clip(session).speed,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _clip(session).speed == 1,
            description="Redo to return to 1x",
            observe=lambda: _clip(session).speed,
        )

        # Save/Reopen keeps the accepted speed document-level.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clip(session).speed == 2,
            description="Undo to 2x before saving",
            observe=lambda: _clip(session).speed,
        )
        driver.save_current_project()
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
        stored_clip = next(
            item
            for track in stored["timeline"]["tracks"]
            for item in track["items"]
            if item["id"] == _BASE_CLIP
        )
        assert stored_clip["time_map"] == {
            "kind": "constant_speed",
            "speed": {"numerator": 2, "denominator": 1},
        }
    finally:
        _dispose_window(window, qt_application)


def test_freeze_inserts_at_the_playhead_with_the_users_duration(
    qt_application: object, tmp_path: Path
) -> None:
    from PySide6.QtWidgets import QLineEdit, QPushButton

    path = _derived_project(tmp_path, name="time_map_freeze.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        before = session.observe()
        before_count = len(before.project.timeline.clips)
        assert before_count == 2
        driver.preview().seek_to_time(Time.seconds(1))
        driver.preview().wait_for_position(Time.seconds(1))

        _expand_time_section(qt_application, driver)
        field = driver.find_child(
            QLineEdit,
            "movix-preview-freeze-duration",
            semantic="the freeze duration field",
        )
        field.setText("0.40")
        insert = driver.find_child(
            QPushButton,
            "movix-preview-freeze-insert",
            semantic="the insert freeze frame button",
        )
        _click(qt_application, insert)

        driver.wait_for(
            lambda: any(
                clip.is_freeze
                for clip in session.observe().project.timeline.clips
            ),
            description="the freeze frame to be inserted",
        )
        after = session.observe()
        assert after.editing.history.entry_count == (
            before.editing.history.entry_count + 1
        )
        freeze = next(
            clip for clip in after.project.timeline.clips if clip.is_freeze
        )
        assert freeze.timeline_range.start == Time.seconds(1)
        assert freeze.timeline_range.duration == Time.frames(10, _EDIT_RATE)
        assert freeze.audio_elements == ()
        assert freeze.video_elements[0].source_range.start == Time.frames(
            25, _EDIT_RATE
        )

        # One Undo removes the whole insertion.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: not any(
                clip.is_freeze
                for clip in session.observe().project.timeline.clips
            ),
            description="Undo to remove the freeze frame",
        )
        assert len(session.observe().project.timeline.clips) == before_count

        # A playhead outside the selected Clip's visible video is refused.
        driver.timeline().select_clip(_OVERLAY_CLIP)
        driver.wait_for(
            lambda: driver.preview().composition_projection() is not None
            and driver.preview().composition_projection().clip_id
            == _OVERLAY_CLIP,
            description="the overlay Clip projection",
        )
        driver.preview().seek_to_time(Time.seconds(1))
        driver.preview().wait_for_position(Time.seconds(1))
        _click(qt_application, insert)
        from PySide6.QtWidgets import QLabel

        feedback = driver.find_child(
            QLabel, "movix-preview-time-feedback", semantic="time-map feedback"
        )
        driver.wait_for(
            lambda: feedback.isVisible() and bool(feedback.text()),
            description="the refusal to be explained",
            observe=feedback.text,
        )
        assert not any(
            clip.is_freeze
            for clip in session.observe().project.timeline.clips
        )
    finally:
        _dispose_window(window, qt_application)


def test_locked_track_disables_the_time_section(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.core import Project

    path = _derived_project(tmp_path, name="locked_time_map.movix")
    stored = Project.load_json(path)
    stored.edit_timeline(stored.timeline.id).set_track_locked("v1", True)
    stored.validate()
    stored.save_json(path)
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        assert session.observe().project.timeline.get_track("v1").locked

        _expand_time_section(qt_application, driver)
        from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton

        field = driver.find_child(
            QLineEdit, "movix-preview-clip-speed", semantic="speed field"
        )
        insert = driver.find_child(
            QPushButton,
            "movix-preview-freeze-insert",
            semantic="insert freeze button",
        )
        feedback = driver.find_child(
            QLabel, "movix-preview-time-feedback", semantic="time-map feedback"
        )
        driver.wait_for(
            lambda: not field.isEnabled() and not insert.isEnabled(),
            description="the locked time controls to disable",
            observe=lambda: (field.isEnabled(), insert.isEnabled()),
        )
        assert "locked" in feedback.text().lower()
        assert session.observe().project.timeline.get_clip(_BASE_CLIP).speed == 1
    finally:
        _dispose_window(window, qt_application)


def test_zh_cn_catalogue_covers_the_time_section(
    qt_application: object, tmp_path: Path
) -> None:
    from movix.ui.qt._translation import _QtTranslationOwner

    owner = _QtTranslationOwner(
        application=qt_application, _locale_name="zh_CN"
    )
    path = _derived_project(tmp_path, name="time_map_zh.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        toggle = _expand_time_section(qt_application, driver)
        from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton

        assert toggle.text() == "速度 / 定格"
        field = driver.find_child(
            QLineEdit, "movix-preview-clip-speed", semantic="speed field"
        )
        assert field.accessibleName() == "片段速度"
        insert = driver.find_child(
            QPushButton,
            "movix-preview-freeze-insert",
            semantic="insert freeze button",
        )
        assert insert.text() == "定格"
        preview = driver.find_child(
            QLabel, "movix-preview-time-preview", semantic="timing preview"
        )
        assert "节目时长" in preview.text()
    finally:
        _dispose_window(window, qt_application)
        owner.close()


# The fixture frames differ by their per-frame band colours and digits. The
# comparison below uses the picture *interior* of the accepted canvas frame, so
# it neither depends on the preview's display geometry nor on the selection
# handle rectangle drawn at the picture edges.
_CANVAS_SIZE = (1_920, 1_080)


def _canvas_region(
    preview: object, box: tuple[int, int, int, int] | None = None
) -> tuple[tuple[int, int, int, int], bytes]:
    """Return the picture interior of the accepted Program frame."""

    raw = _frame_raw(preview)
    assert raw is not None
    width, height = _CANVAS_SIZE
    if box is None:
        xs: list[int] = []
        ys: list[int] = []
        for y in range(0, height, 4):
            row = y * width * 3
            for x in range(0, width, 4):
                offset = row + x * 3
                if raw[offset] > 24 or raw[offset + 1] > 24 or raw[offset + 2] > 24:
                    xs.append(x)
                    ys.append(y)
        assert xs and ys, "the accepted Program frame has no picture"
        box = (min(xs), max(xs), min(ys), max(ys))
    left, right, top, bottom = box
    inset_x = max(2, (right - left) // 12)
    inset_y = max(2, (bottom - top) // 12)
    rows = []
    for y in range(top + inset_y, bottom - inset_y + 1):
        row = y * width * 3
        rows.append(
            raw[
                row + (left + inset_x) * 3 : row + (right - inset_x + 1) * 3
            ]
        )
    return box, b"".join(rows)


def _capture(preview: object, box: tuple[int, int, int, int] | None = None):
    return _canvas_region(preview, box)


def _distance(left: bytes, right: bytes) -> float:
    assert len(left) == len(right)
    total = 0
    for index in range(0, len(left), 3):
        total += abs(left[index] - right[index])
        total += abs(left[index + 1] - right[index + 1])
        total += abs(left[index + 2] - right[index + 2])
    return total / (len(left) / 3)


def _cleared_project(directory: Path, *, name: str) -> Path:
    """Derived real-media project without the extra top overlay Clip."""

    from movix.core import Project

    path = _derived_project(directory, name=name)
    project = Project.load_json(path)
    project.edit_timeline(project.timeline.id).remove_clip(_OVERLAY_CLIP)
    project.validate()
    project.save_json(path)
    return path


def _open_base(
    window: WorkspaceWindow, driver: WorkspaceDriver, project: Path
) -> object:
    """Open a real-media project and select the base Clip's picture."""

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
    driver.wait_for(
        lambda: preview.has_preview_image()
        and preview.displayed_frame_size() == (1_920, 1_080),
        description="initial accepted Program frame",
        timeout_ms=30_000,
    )
    timeline.select_clip(_BASE_CLIP)
    driver.wait_for(
        lambda: preview.composition_frame_visible(),
        description="the base Clip composition frame",
        observe=preview.composition_frame_visible,
        timeout_ms=30_000,
    )
    return preview


def _seek(driver: WorkspaceDriver, preview: object, target: Time) -> None:
    preview.seek_to_time(target)
    preview.wait_for_position(target)
    driver.process_events()


def _at(frames: int) -> Time:
    return Time.frames(frames, _EDIT_RATE)


def test_speed_and_freeze_change_the_real_preview_frame(
    qt_application: object, tmp_path: Path
) -> None:
    """Preview pixels follow the same program -> source mapping as Export."""

    path = _cleared_project(tmp_path, name="time_map_pixels.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        preview = _open_base(window, driver, path)
        session = _session(window)

        _seek(driver, preview, _at(12))
        box, at_twelve = _capture(preview)
        _seek(driver, preview, _at(24))
        _, at_twenty_four = _capture(preview, box)
        _seek(driver, preview, _at(5))
        _, at_five = _capture(preview, box)
        assert _distance(at_twelve, at_twenty_four) > 5
        assert _distance(at_five, at_twelve) > 5

        # 2x: program frame 12 plays the source frame 1x plays at frame 24.
        _expand_time_section(qt_application, driver)
        _type_and_apply(qt_application, driver, "2.00")
        driver.wait_for(
            lambda: _clip(session).speed == 2,
            description="the 2x speed to commit",
            observe=lambda: _clip(session).speed,
        )
        _seek(driver, preview, _at(12))
        driver.wait_for(
            lambda: _distance(_capture(preview, box)[1], at_twenty_four) < 2,
            description="the 2x preview frame to map to the doubled source",
            observe=lambda: _distance(_capture(preview, box)[1], at_twenty_four),
            timeout_ms=30_000,
        )
        _, doubled = _capture(preview, box)
        assert _distance(doubled, at_twelve) > 5

        # 0.5x: program frame 10 plays the source frame 1x plays at frame 5.
        _type_and_apply(qt_application, driver, "0.50")
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(1, 2),
            description="the 0.5x speed to commit",
            observe=lambda: _clip(session).speed,
        )
        _seek(driver, preview, _at(10))
        driver.wait_for(
            lambda: _distance(_capture(preview, box)[1], at_five) < 2,
            description="the 0.5x preview frame to map to the halved source",
            observe=lambda: _distance(_capture(preview, box)[1], at_five),
            timeout_ms=30_000,
        )

        # Restoring 1x brings the original frame back at program frame 12.
        from PySide6.QtWidgets import QPushButton

        _click(
            qt_application,
            driver.find_child(
                QPushButton,
                "movix-preview-clip-speed-reset",
                semantic="the restore 1x button",
            ),
        )
        driver.wait_for(
            lambda: _clip(session).speed == 1,
            description="the Clip to return to 1x",
            observe=lambda: _clip(session).speed,
        )
        _seek(driver, preview, _at(12))
        driver.wait_for(
            lambda: _distance(_capture(preview, box)[1], at_twelve) < 2,
            description="the 1x preview frame to come back",
            observe=lambda: _distance(_capture(preview, box)[1], at_twelve),
            timeout_ms=30_000,
        )
    finally:
        _dispose_window(window, qt_application)


def test_freeze_holds_the_preview_frame(
    qt_application: object, tmp_path: Path
) -> None:
    from PySide6.QtWidgets import QLineEdit, QPushButton

    path = _cleared_project(tmp_path, name="time_map_freeze_pixels.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        preview = _open_base(window, driver, path)
        session = _session(window)

        _seek(driver, preview, _at(12))
        box, held = _capture(preview)
        _seek(driver, preview, _at(20))
        _, later = _capture(preview, box)
        assert _distance(held, later) > 5

        # The freeze is inserted at the playhead, so return to frame 12.
        _seek(driver, preview, _at(12))
        _expand_time_section(qt_application, driver)
        driver.find_child(
            QLineEdit,
            "movix-preview-freeze-duration",
            semantic="the freeze duration field",
        ).setText("0.40")
        _click(
            qt_application,
            driver.find_child(
                QPushButton,
                "movix-preview-freeze-insert",
                semantic="the insert freeze frame button",
            ),
        )
        driver.wait_for(
            lambda: any(
                clip.is_freeze
                for clip in session.observe().project.timeline.clips
            ),
            description="the freeze frame to be inserted",
        )

        # Every instant inside the frozen interval shows the held source frame,
        # including the ones the 1x transport showed as a different frame.
        for offset in (1, 5, 9):
            _seek(driver, preview, _at(12 + offset))
            driver.wait_for(
                lambda: _distance(_capture(preview, box)[1], held) < 2,
                description="the frozen preview frame to hold",
                observe=lambda: _distance(_capture(preview, box)[1], held),
                timeout_ms=30_000,
            )
        # Right after the freeze the original mapping resumes.
        _seek(driver, preview, _at(24))
        driver.wait_for(
            lambda: _distance(_capture(preview, box)[1], held) > 5,
            description="the preview to resume after the freeze interval",
            observe=lambda: _distance(_capture(preview, box)[1], held),
            timeout_ms=30_000,
        )
    finally:
        _dispose_window(window, qt_application)


def test_exact_speed_text_survives_enter_tab_and_reconfirm(
    qt_application: object, tmp_path: Path
) -> None:
    """An accepted exact speed is never re-parsed from a rounded display."""

    path = _derived_project(tmp_path, name="exact_speed_text.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        _expand_time_section(qt_application, driver)
        field = _speed_field(driver)
        assert field.text() == "1"
        baseline = session.observe()

        _type_speed(qt_application, driver, "1/3", commit="enter")
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(1, 3),
            description="the 1/3 speed to commit",
            observe=lambda: _clip(session).speed,
        )
        assert field.text() == "1/3"
        after_first = session.observe()
        assert after_first.editing.history.entry_count == (
            baseline.editing.history.entry_count + 1
        )

        # Losing focus on an unedited exact value is not a new value.
        _type_speed(qt_application, driver, "", commit=None)
        field.setText("1/3")
        _type_speed(qt_application, driver, "", commit="tab")
        assert _clip(session).speed == Fraction(1, 3)
        assert field.text() == "1/3"
        assert session.observe().editing == after_first.editing

        # Repeating the confirmation is a no-op too.
        _apply_speed(qt_application, driver)
        assert session.observe().editing == after_first.editing
        assert field.text() == "1/3"

        # A second exact value commits once and keeps its exact text.
        _type_speed(qt_application, driver, "2/3", commit="tab")
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(2, 3),
            description="the 2/3 speed to commit",
            observe=lambda: _clip(session).speed,
        )
        assert field.text() == "2/3"
        after_second = session.observe()
        assert after_second.editing.history.entry_count == (
            baseline.editing.history.entry_count + 2
        )
        _type_speed(qt_application, driver, "", commit="tab")
        assert session.observe().editing == after_second.editing
        assert field.text() == "2/3"

        # Undo/Redo republish the exact accepted text.
        driver.timeline().click_undo()
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(1, 3),
            description="Undo back to 1/3",
            observe=lambda: _clip(session).speed,
        )
        driver.wait_for(
            lambda: field.text() == "1/3",
            description="the exact 1/3 text after Undo",
            observe=field.text,
        )
        driver.timeline().click_redo()
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(2, 3),
            description="Redo back to 2/3",
            observe=lambda: _clip(session).speed,
        )
        driver.wait_for(
            lambda: field.text() == "2/3",
            description="the exact 2/3 text after Redo",
            observe=field.text,
        )

        # Save/Reopen keeps the exact rational, not a rounded decimal.
        driver.save_current_project()
        stored = json.loads(Path(path).read_text(encoding="utf-8"))
        stored_clip = next(
            item
            for track in stored["timeline"]["tracks"]
            for item in track["items"]
            if item["id"] == _BASE_CLIP
        )
        assert stored_clip["time_map"]["speed"] == {
            "numerator": 2,
            "denominator": 3,
        }
    finally:
        _dispose_window(window, qt_application)


def test_reopened_project_republishes_the_exact_speed(
    qt_application: object, tmp_path: Path
) -> None:
    path = _derived_project(tmp_path, name="exact_speed_reopen.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        _expand_time_section(qt_application, driver)
        _type_speed(qt_application, driver, "1/3", commit="enter")
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(1, 3),
            description="the 1/3 speed to commit",
        )
        driver.save_current_project()
    finally:
        _dispose_window(window, qt_application)

    reopened = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(reopened, application=qt_application)
        _open(reopened, driver, path)
        _select_base(driver, qt_application)
        session = _session(reopened)
        assert _clip(session).speed == Fraction(1, 3)
        _expand_time_section(qt_application, driver)
        assert _speed_field(driver).text() == "1/3"
        # The reopened field is unedited, so a focus-out commits nothing.
        before = session.observe()
        _type_speed(qt_application, driver, "", commit="tab")
        assert session.observe().editing == before.editing
        assert _clip(session).speed == Fraction(1, 3)
    finally:
        _dispose_window(reopened, qt_application)


def test_uncommitted_candidate_previews_the_program_duration(
    qt_application: object, tmp_path: Path
) -> None:
    """A typed candidate updates the prediction and nothing else."""

    path = _derived_project(tmp_path, name="speed_candidate.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        _expand_time_section(qt_application, driver)
        preview = _preview_label(driver)
        assert "(40f)" in preview.text()
        before = session.observe()

        _type_speed(qt_application, driver, "2")
        driver.wait_for(
            lambda: "(20f)" in preview.text(),
            description="the candidate program duration",
            observe=preview.text,
        )
        assert _clip(session).speed == 1
        assert session.observe().editing == before.editing
        assert session.observe().state == before.state
        assert not _feedback_label(driver).isVisible()

        # The same prediction becomes the committed value on confirmation.
        _type_speed(qt_application, driver, "", commit="enter")
        driver.wait_for(
            lambda: _clip(session).speed == 2,
            description="the candidate to commit",
            observe=lambda: _clip(session).speed,
        )
        assert _speed_field(driver).text() == "2"
        assert "(20f)" in preview.text()
    finally:
        _dispose_window(window, qt_application)


def test_illegal_candidates_report_and_cancel_restores(
    qt_application: object, tmp_path: Path
) -> None:
    path = _derived_project(tmp_path, name="speed_candidate_errors.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        _expand_time_section(qt_application, driver)
        field = _speed_field(driver)
        preview = _preview_label(driver)
        feedback = _feedback_label(driver)
        before = session.observe()

        # Unparsable text: accurate reason, accepted prediction kept.
        _type_speed(qt_application, driver, "abc")
        assert feedback.isVisible()
        assert "number or a fraction" in feedback.text()
        assert "(40f)" in preview.text()
        _type_speed(qt_application, driver, "", commit="enter")
        assert field.text() == "1"
        assert session.observe().editing == before.editing

        # Blank text is refused the same way and restores the accepted value.
        field.setText("")
        _type_speed(qt_application, driver, "", commit="tab")
        assert field.text() == "1"
        assert feedback.isVisible()
        assert session.observe().editing == before.editing

        # Out of range: the reason names the closed range.
        _type_speed(qt_application, driver, "0", commit=None)
        assert "between 0.10 and 16.00" in feedback.text()
        _type_speed(qt_application, driver, "", commit="escape")
        assert field.text() == "1"
        assert not feedback.isVisible()
        assert "(40f)" in preview.text()
        assert session.observe().editing == before.editing

        # Escape discards a valid candidate without a transaction.
        _type_speed(qt_application, driver, "3", commit=None)
        assert "(13f)" in preview.text()
        _type_speed(qt_application, driver, "", commit="escape")
        assert field.text() == "1"
        assert "(40f)" in preview.text()
        assert session.observe().editing == before.editing

        # A speed that would leave less than one edit frame is refused with its
        # own reason: the 8-frame overlay Clip cannot play at 16x.
        driver.timeline().select_clip(_OVERLAY_CLIP)
        driver.wait_for(
            lambda: driver.preview().composition_projection() is not None
            and driver.preview().composition_projection().clip_id
            == _OVERLAY_CLIP,
            description="the overlay Clip projection",
        )
        _type_speed(qt_application, driver, "16", commit=None)
        assert "less than one edit frame" in feedback.text()
        assert _speed_field(driver).text() == "16"
        _type_speed(qt_application, driver, "", commit="enter")
        assert _speed_field(driver).text() == "1"
        assert (
            session.observe().project.timeline.get_clip(_OVERLAY_CLIP).speed == 1
        )
    finally:
        _dispose_window(window, qt_application)


def test_switching_targets_republishes_each_accepted_exact_text(
    qt_application: object, tmp_path: Path
) -> None:
    path = _derived_project(tmp_path, name="speed_target_switch.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        session = _session(window)
        _expand_time_section(qt_application, driver)
        _type_speed(qt_application, driver, "1/3", commit="enter")
        driver.wait_for(
            lambda: _clip(session).speed == Fraction(1, 3),
            description="the 1/3 speed to commit",
        )
        before = session.observe()

        # Cancelling the draft keeps the accepted value, then each target
        # publishes its own accepted text when the selection changes.
        _type_speed(qt_application, driver, "3", commit=None)
        _type_speed(qt_application, driver, "", commit="escape")
        assert _speed_field(driver).text() == "1/3"
        driver.timeline().select_clip(_OVERLAY_CLIP)
        driver.wait_for(
            lambda: driver.preview().composition_projection() is not None
            and driver.preview().composition_projection().clip_id
            == _OVERLAY_CLIP,
            description="the overlay Clip projection",
        )
        driver.wait_for(
            lambda: _speed_field(driver).text() == "1",
            description="the overlay Clip's accepted speed text",
            observe=lambda: _speed_field(driver).text(),
        )

        driver.timeline().select_clip(_BASE_CLIP)
        driver.wait_for(
            lambda: _speed_field(driver).text() == "1/3",
            description="the base Clip's exact accepted text",
            observe=lambda: _speed_field(driver).text(),
        )
        assert session.observe().editing == before.editing
        assert (
            session.observe().project.timeline.get_clip(_OVERLAY_CLIP).speed == 1
        )
    finally:
        _dispose_window(window, qt_application)


def test_expanded_time_section_fits_the_narrow_inspector(
    qt_application: object, tmp_path: Path
) -> None:
    """The expanded section adds no horizontal requirement to the Inspector."""

    from PySide6.QtWidgets import (
        QAbstractButton,
        QComboBox,
        QLabel,
        QLineEdit,
        QWidget,
    )

    path = _derived_project(tmp_path, name="time_section_layout.movix")
    window = WorkspaceWindow()
    try:
        driver = WorkspaceDriver(window, application=qt_application)
        _open(window, driver, path)
        _select_base(driver, qt_application)
        window.resize(1_280, 800)
        driver.process_events()
        runtime = window._current_runtime()
        scroll = runtime.program_settings_panel.inspector.stack.currentWidget()
        content = scroll.widget()
        collapsed_minimum = content.minimumSizeHint().width()

        toggle = _expand_time_section(qt_application, driver)
        assert toggle.isChecked()
        driver.process_events()
        expanded_minimum = content.minimumSizeHint().width()
        assert expanded_minimum == collapsed_minimum

        time_section = content.findChild(QWidget, "movix-preview-time-map")
        assert time_section is not None and time_section.isVisible()
        # The section's own minimum stays inside the page minimum, so it can
        # never be the reason a narrow Inspector overflows.
        assert time_section.minimumSizeHint().width() <= expanded_minimum
        assert time_section.width() <= content.width()
        for widget in time_section.findChildren(QWidget):
            if not isinstance(
                widget, (QAbstractButton, QComboBox, QLabel, QLineEdit)
            ):
                continue
            if not widget.isVisibleTo(time_section):
                continue
            assert widget.width() >= widget.minimumSizeHint().width()
    finally:
        _dispose_window(window, qt_application)
