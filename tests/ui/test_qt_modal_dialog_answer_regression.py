"""Long-term regressions for the semantic Driver's modal-dialog answering.

The UI baseline failure these regressions pin down: the Driver armed an answer
for the dialog a user gesture was about to open and then retried through a
zero-delay timer, at most 100 times. A gesture that pumps unrelated Qt events
between arming and the real dialog spent that budget, so the answerer marked an
error nobody could read while ``QDialog.exec()`` kept running its nested loop -
pytest never regained control and the run simply hung.

``tests/ui/support/semantic.py`` now polls on a wall-clock bound and owns the
exact dialog it answers. The scenarios here drive the real
``WorkspaceDriver``/``TimelineDriver`` prompt paths and real Qt dialogs; the
injected events are unrelated to the dialog and provably outnumber the retired
attempt budget, because one zero-delay retry is consumed per event-loop turn.

The marker prompt used to abort the process here with Qt's "object destroyed
while one of its QML signal handlers is in progress" fast-fail. Its root cause
was the marker action menu's row model, not this answer mechanism: closing the
menu re-evaluated the Repeater and destroyed the clicked row delegate during
that delegate's own handler. ``timeline_leaf.qml`` now snapshots the rows like
the Track menu already did, and
``tests/ui/test_qt_sequence_marker_semantic.py`` owns that path's regression -
including a burst injection through the ``before_gesture`` hook and a
subprocess guard for the native abort.

A hang cannot be asserted away from inside the hung test, so the per-test
process watchdog in ``tests/ui/conftest.py`` remains the bound for a
reintroduced defect; ``tests/ui/test_qt_hang_watchdog.py`` proves that bound.
"""

from __future__ import annotations

from pathlib import Path
import time
from typing import Any

import pytest

from tests.ui.support import WorkspaceDriver
from tests.ui.support.semantic import (
    _InputDialogAnswer,
    _ModalDialogAnswer,
    _find_input_dialog,
    wait_for,
)


pytest.importorskip("PySide6")


_FIXTURES = Path(__file__).parents[1] / "fixtures" / "media"
_PROJECT_FIXTURE = _FIXTURES / "linked_av_project.movix.json"
# One zero-delay retry is consumed per event-loop turn, so this burst would
# have spent the retired 100-attempt budget more than ten times over.
_BURST_TURNS = 1_200
# Short bound for the negative scenarios: they verify the bounded failure, not
# the production 15 s bound.
_FAST_BOUND_MS = 400


def _dispose(window: Any, application: Any) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    window.hide()
    window.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    application.processEvents()


def _open_workspace(window: Any, application: Any) -> WorkspaceDriver:
    opened = window.open_project(_PROJECT_FIXTURE)
    assert opened is not None
    window.resize(1_560, 900)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.track_count() >= 2,
        description="the fixture Tracks to render",
        observe=timeline.track_count,
    )
    return workspace


def _session(window: Any) -> Any:
    state = window.workspace.observe()
    tab = next(item for item in state.tabs if item.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _track_name(session: Any, index: int = 0) -> str:
    return session.observe().project.timeline.tracks[index].name


def _track_name_by_id(session: Any, track_id: str) -> str:
    """Read one Track's name by identity, not by display or Core position."""

    return session.observe().project.timeline.get_track(track_id).name


def _shown_dialogs() -> list[Any]:
    from PySide6.QtWidgets import QApplication, QDialog

    return [
        widget
        for widget in QApplication.topLevelWidgets()
        if isinstance(widget, QDialog) and widget.isVisible()
    ]


def _pump_unrelated_events(*, turns: int = _BURST_TURNS) -> int:
    """Pump unrelated Qt events; return the turns with nothing to answer.

    The events are ordinary event-loop turns with no dialog on screen - the
    same turns in which the retired answerer spent one zero-delay retry each.
    The returned count is therefore the number of attempts that budget would
    have consumed before the gesture even happened.
    """

    from PySide6.QtCore import QCoreApplication, QEventLoop

    empty_turns = 0
    for _ in range(turns):
        QCoreApplication.processEvents(QEventLoop.ProcessEventsFlag.AllEvents)
        if not _shown_dialogs():
            empty_turns += 1
    return empty_turns


def test_track_rename_prompt_is_answered_after_a_long_event_burst(
    qt_application: Any,
) -> None:
    """A burst before the gesture must not silence the Track rename prompt."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace = _open_workspace(window, qt_application)
        timeline = workspace.timeline()
        session = _session(window)
        bursts: list[int] = []

        def pump() -> None:
            bursts.append(_pump_unrelated_events())

        # The semantic driver addresses the rendered lane; the assertion reads
        # the same Track identity, so a presentation-only lane order change
        # cannot silently verify another Track.
        renamed_track_id = timeline.visible_track_ids()[0]
        timeline.rename_track(
            0,
            "Burst Renamed",
            before_gesture=pump,
        )

        assert bursts == [_BURST_TURNS], (
            f"the burst ran {bursts} turns with a dialog on screen; the "
            "scenario must pump events before the prompt exists"
        )
        workspace.wait_for(
            lambda: _track_name_by_id(session, renamed_track_id)
            == "Burst Renamed",
            description="the burst-renamed Track to publish",
            observe=lambda: _track_name_by_id(session, renamed_track_id),
        )
        assert _shown_dialogs() == []
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_main_track_confirmation_is_answered_after_a_long_event_burst(
    qt_application: Any,
) -> None:
    """The choice dialog survives the same burst before the gesture."""

    from movix.core import TrackKind
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        workspace = _open_workspace(window, qt_application)
        timeline = workspace.timeline()
        session = _session(window)
        observed = session.observe()
        main_track_id = observed.project.sequence.main_media_track_id
        tracks = observed.project.timeline.tracks
        # "Set as Main Track" is offered for a MEDIA Track that is not main;
        # the driver addresses the rendered lane of that Track identity.
        target_track = next(
            track
            for track in tracks
            if track.kind is TrackKind.MEDIA and track.id != main_track_id
        )
        index = timeline.track_index(target_track.id)
        bursts: list[int] = []

        def pump() -> None:
            bursts.append(_pump_unrelated_events())

        timeline.set_main_track(index, before_gesture=pump)

        assert bursts == [_BURST_TURNS], (
            f"the burst ran {bursts} turns with a dialog on screen; the "
            "scenario must pump events before the confirmation exists"
        )
        workspace.wait_for(
            lambda: timeline.main_badge_visible(
                timeline.track_index(target_track.id)
            )
            is True,
            description="the main Track badge after the burst",
            observe=lambda: timeline.main_badge_visible(
                timeline.track_index(target_track.id)
            ),
        )
        assert session.observe().project.sequence.main_media_track_id == (
            target_track.id
        )
        assert _shown_dialogs() == []
    finally:
        _dispose(window, qt_application)

def test_missing_prompt_ends_with_a_bounded_diagnostic(
    qt_application: Any,
) -> None:
    """A target that never appears fails inside the bound and names itself."""

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        window.show()
        qt_application.processEvents()
        answer = _InputDialogAnswer(
            description="Burst Track prompt",
            value="never typed",
            accept=True,
            owner=window,
            timeout_ms=_FAST_BOUND_MS,
        )
        started = time.monotonic()
        answer.arm()
        wait_for(
            lambda: answer.finished,
            description="the missing prompt to reach its bound",
            observe=answer.observe,
            timeout_ms=5_000,
            application=qt_application,
        )
        elapsed = time.monotonic() - started

        assert answer.error is not None
        assert "Burst Track prompt did not appear" in str(answer.error)
        assert answer.empty_polls > 0
        assert elapsed < 5.0, f"the bounded wait took {elapsed:.1f} s"
    finally:
        _dispose(window, qt_application)


def test_failed_answer_rejects_the_identified_prompt_and_reports(
    qt_application: Any,
) -> None:
    """An answer that cannot run closes its own loop and never passes."""

    from PySide6.QtWidgets import QInputDialog

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    prompt = None
    try:
        window.show()
        qt_application.processEvents()

        def refuse(dialog: Any) -> None:
            raise AssertionError("the prompt has no usable action")

        answer = _ModalDialogAnswer(
            description="Track prompt",
            find=_find_input_dialog,
            answer=refuse,
            owner=window,
            timeout_ms=5_000,
        )
        answer.arm()
        prompt = QInputDialog(window)
        prompt.setWindowTitle("Track name:")
        prompt.setTextValue("V1")
        prompt.show()
        wait_for(
            lambda: answer.finished,
            description="the refusing answer to close the prompt",
            observe=answer.observe,
            timeout_ms=5_000,
            application=qt_application,
        )

        assert answer.error is not None
        assert "the prompt has no usable action" in str(answer.error)
        # The identified prompt is closed, so the gesture's nested loop ends.
        assert not prompt.isVisible()
    finally:
        if prompt is not None and prompt.isVisible():
            prompt.close()
        _dispose(window, qt_application)


def test_prompt_open_before_arming_is_never_answered(
    qt_application: Any,
) -> None:
    """A dialog that already existed is not this gesture's dialog."""

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QInputDialog

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    unrelated = None
    try:
        window.show()
        qt_application.processEvents()
        unrelated = QInputDialog(None)
        unrelated.setWindowTitle("Unrelated prompt")
        unrelated.setTextValue("untouched")
        unrelated.setWindowModality(Qt.WindowModality.ApplicationModal)
        unrelated.show()
        qt_application.processEvents()
        assert QApplication.activeModalWidget() is unrelated

        answer = _InputDialogAnswer(
            description="Track prompt",
            value="typed by mistake",
            accept=True,
            owner=window,
            timeout_ms=_FAST_BOUND_MS,
        )
        answer.arm()
        wait_for(
            lambda: answer.finished,
            description="the answerer to refuse the pre-existing prompt",
            observe=answer.observe,
            timeout_ms=5_000,
            application=qt_application,
        )

        assert answer.error is not None
        assert "Track prompt did not appear" in str(answer.error)
        assert unrelated.isVisible()
        assert unrelated.textValue() == "untouched"
    finally:
        if unrelated is not None:
            unrelated.close()
        _dispose(window, qt_application)


def test_prompt_of_another_window_is_never_answered(
    qt_application: Any,
) -> None:
    """A prompt owned by a different window is left completely alone."""

    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication, QInputDialog, QWidget

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    other = QWidget()
    unrelated = None
    try:
        window.show()
        other.setWindowTitle("Other window")
        other.resize(600, 400)
        other.show()
        qt_application.processEvents()

        answer = _InputDialogAnswer(
            description="Track prompt",
            value="typed by mistake",
            accept=True,
            owner=window,
            timeout_ms=_FAST_BOUND_MS,
        )
        answer.arm()
        # Appears after arming, so only the owning window can veto it.
        unrelated = QInputDialog(other)
        unrelated.setWindowTitle("Other window prompt")
        unrelated.setTextValue("untouched")
        unrelated.setWindowModality(Qt.WindowModality.ApplicationModal)
        unrelated.show()
        qt_application.processEvents()
        assert QApplication.activeModalWidget() is unrelated

        wait_for(
            lambda: answer.finished,
            description="the answerer to refuse a foreign prompt",
            observe=answer.observe,
            timeout_ms=5_000,
            application=qt_application,
        )

        assert answer.error is not None
        assert "Track prompt did not appear" in str(answer.error)
        assert "Other window prompt" not in str(answer.error)
        assert unrelated.isVisible()
        assert unrelated.textValue() == "untouched"
    finally:
        if unrelated is not None:
            unrelated.close()
        other.close()
        _dispose(window, qt_application)


def test_finished_answerer_ignores_a_later_prompt(
    qt_application: Any,
) -> None:
    """Answering one prompt must not leave a poller behind for the next."""

    from PySide6.QtWidgets import QInputDialog

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    first = None
    later = None
    try:
        window.show()
        qt_application.processEvents()
        answer = _InputDialogAnswer(
            description="First Track prompt",
            value="First",
            accept=True,
            owner=window,
            timeout_ms=5_000,
        )
        answer.arm()
        first = QInputDialog(window)
        first.setWindowTitle("Track name:")
        first.setTextValue("V1")
        first.show()
        wait_for(
            lambda: answer.finished,
            description="the first prompt to be answered",
            observe=answer.observe,
            timeout_ms=5_000,
            application=qt_application,
        )
        assert answer.error is None
        assert first.textValue() == "First"
        assert not first.isVisible()
        polls = answer.poll_attempts

        later = QInputDialog(window)
        later.setWindowTitle("Second Track name:")
        later.setTextValue("Second")
        later.show()
        for _ in range(200):
            qt_application.processEvents()
        assert answer.poll_attempts == polls
        assert later.isVisible()
        assert later.textValue() == "Second"
    finally:
        if later is not None and later.isVisible():
            later.close()
        if first is not None and first.isVisible():
            first.close()
        _dispose(window, qt_application)


def test_stopped_answerer_ignores_a_later_prompt(
    qt_application: Any,
) -> None:
    """A gesture that raised leaves no poller behind either.

    The Drivers stop their answer in a ``finally``, so a prompt opened by a
    later operation is never answered by the abandoned one.
    """

    from PySide6.QtWidgets import QInputDialog

    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    later = None
    try:
        window.show()
        qt_application.processEvents()
        answer = _InputDialogAnswer(
            description="Abandoned Track prompt",
            value="typed by mistake",
            accept=True,
            owner=window,
            timeout_ms=5_000,
        )
        answer.arm()
        answer.stop()
        assert answer.finished
        polls = answer.poll_attempts

        later = QInputDialog(window)
        later.setWindowTitle("Later Track name:")
        later.setTextValue("Kept")
        later.show()
        for _ in range(200):
            qt_application.processEvents()
        assert answer.poll_attempts == polls
        assert answer.error is None
        assert later.isVisible()
        assert later.textValue() == "Kept"
    finally:
        if later is not None and later.isVisible():
            later.close()
        _dispose(window, qt_application)
