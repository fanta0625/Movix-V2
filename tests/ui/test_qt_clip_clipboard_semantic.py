"""Semantic Qt tests for the Clip Copy / Paste / Duplicate product loop.

OPEN-055: the real WorkspaceWindow, the unique WorkspaceCommandRouter and
the unified ProjectSession history drive selection -> Copy -> explicit
target Media Track -> playhead -> Paste -> landed copy -> Undo/Redo ->
Save/Reopen, plus Duplicate, the Product > Edit entries, the Ctrl+C /
Ctrl+V / Ctrl+D shortcuts, locked/missing targets, collision, the
text-input exception and one atomic history entry per paste.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

pytestmark = pytest.mark.skipif(
    importlib.util.find_spec('PySide6') is None,
    reason='PySide6 is not installed',
)

from movix.core import (
    MediaPathFlavor,
    Project,
    ProjectDocumentContext,
    Time,
    TimeRange,
    TrackKind,
)
from movix.core._project_codec import (
    project_from_bytes,
    project_to_bytes,
)

from tests.ui.support.composite import av_clip, video_clip

_FIXTURES = Path(__file__).parents[1] / 'fixtures' / 'media'
_MEDIA = 'av_sync_preview.mp4'


def _flavor() -> MediaPathFlavor:
    return (
        MediaPathFlavor.WINDOWS
        if os.name == 'nt'
        else MediaPathFlavor.POSIX
    )


def _base_project(path: Path):
    shutil.copy2((_FIXTURES / _MEDIA).resolve(), path.parent / _MEDIA)
    source_context = ProjectDocumentContext(
        _flavor(),
        str(
            (_FIXTURES / 'av_sync_preview_project.movix.json').resolve()
        ).replace('\\', '/'),
    )
    project = project_from_bytes(
        (_FIXTURES / 'av_sync_preview_project.movix.json').read_bytes(),
        source_context=source_context,
    )
    editor = project.edit_timeline(project.timeline.id)
    for track in tuple(project.timeline.tracks):
        for item in tuple(track.items):
            editor.remove_clip(item.id)
        editor.remove_track(track.id)
    return project


def _write_project(path: Path, project: Project) -> Path:
    target_context = ProjectDocumentContext(
        _flavor(), str(path.resolve()).replace('\\', '/')
    )
    path.write_bytes(project_to_bytes(project, target_context=target_context))
    return path


def _project_file(path: Path, *, second_start: Time = Time.seconds(12)) -> Path:
    project = _base_project(path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        name='V1', kind=TrackKind.MEDIA, track_id='v1', sync_locked=False
    )
    editor.add_track(
        name='V2', kind=TrackKind.MEDIA, track_id='v2', sync_locked=False
    )
    editor.set_main_media_track('v1')
    editor.insert_clip(
        'v1',
        av_clip(
            'clip-1',
            'sync-asset',
            'video-stream-0',
            'audio-stream-1',
            duration=Time.seconds(4),
            timeline_start=Time.zero(),
            source_start=Time.seconds(1),
            name='Shot A',
        ),
    )
    editor.insert_clip(
        'v1',
        video_clip(
            'clip-2',
            'sync-asset',
            'video-stream-0',
            duration=Time.seconds(4),
            timeline_start=second_start,
            source_start=Time.seconds(8),
            name='Shot B',
        ),
    )
    return _write_project(path, project)


def _transition_project_file(path: Path) -> Path:
    """Two adjacent Clips with a Cross Dissolve and legal source handles.

    The clips sit on V1 over real, decodable media and V2 is a free target
    Track, so a Paste can prove the copied cut through the real media and
    handle owners before it lands.
    """

    project = _base_project(path)
    editor = project.edit_timeline(project.timeline.id)
    editor.add_track(
        name='V1', kind=TrackKind.MEDIA, track_id='v1', sync_locked=False
    )
    editor.add_track(
        name='V2', kind=TrackKind.MEDIA, track_id='v2', sync_locked=False
    )
    editor.set_main_media_track('v1')
    editor.insert_clip(
        'v1',
        video_clip(
            'clip-1',
            'sync-asset',
            'video-stream-0',
            duration=Time.seconds(4),
            timeline_start=Time.zero(),
            source_start=Time.seconds(1),
        ),
    )
    editor.insert_clip(
        'v1',
        video_clip(
            'clip-2',
            'sync-asset',
            'video-stream-0',
            duration=Time.seconds(4),
            timeline_start=Time.seconds(4),
            source_start=Time.seconds(2),
        ),
    )
    from movix.core import (
        Timeline,
        Transition,
        TransitionAlignment,
        TransitionKind,
    )

    timeline = project.timeline
    project._replace_timeline(
        Timeline(
            timeline.id,
            timeline.name,
            timeline.tracks,
            timeline.metadata,
            transitions=(
                Transition(
                    'transition-1',
                    TransitionKind.CROSS_DISSOLVE,
                    'v1',
                    'clip-1',
                    5,
                    TransitionAlignment.CENTER,
                    'clip-2',
                ),
            ),
        )
    )
    return _write_project(path, project)


def _session(window: object) -> object:
    state = window.workspace.observe()
    tab = next(tab for tab in state.tabs if tab.is_current)
    return window.workspace.get_project_session(
        tab_id=tab.tab_id,
        session_id=tab.session_id,
    )


def _activate_source(window: object, application: object, driver) -> object:
    """Load one Asset so the patch area (and its track targets) is available."""

    media = driver.media_panel()
    asset_id = media.root.projections[0].asset_id
    media.double_click_asset(asset_id)
    application.processEvents()
    runtime = window._current_runtime()
    source_runtime = None if runtime is None else runtime.source_runtime
    driver.wait_for(
        lambda: source_runtime is not None
        and not source_runtime._current_observation_checking,
        description='activated source media observation to settle',
        timeout_ms=10_000,
    )
    return driver.source_monitor()


def _open(window: object, application: object, path: Path, *targets: str):
    from tests.ui.support import WorkspaceDriver

    assert window.open_project(path) is not None
    window.resize(1_920, 1_080)
    window.show()
    application.processEvents()
    workspace = WorkspaceDriver(window, application=application)
    timeline = workspace.timeline()
    workspace.wait_for(
        lambda: timeline.rendered_card_count() >= 1,
        description='rendered composite cards to appear',
        observe=timeline.rendered_card_count,
    )
    source = _activate_source(window, application, workspace)
    for track_id in targets:
        source.toggle_track_target(track_id)
        workspace.wait_for(
            lambda track=track_id: source.track_target_active(track),
            description=f'track target {track_id} to be set',
        )
    runtime = window._current_runtime()
    workspace.wait_for(
        lambda: runtime.preview_runtime._edit_rate is not None,
        description='Preview transport to configure the edit rate',
    )
    # Setting a track target leaves command focus in the Source Monitor, so the
    # user goes back to the Timeline before editing; the Timeline owns Copy,
    # Paste and Duplicate just like Delete and Split.
    timeline.focus_timeline()
    workspace.wait_for(
        lambda: 'Focus the Timeline first.'
        not in timeline.edit_action_status_tip('paste'),
        description='the Timeline to own command focus again',
    )
    return workspace, timeline, _session(window)


def _dispose(window: object, application: object) -> None:
    window.hide()
    window.deleteLater()
    application.processEvents()


def _seek(workspace: object, timeline: object, target: Time):
    workspace.preview().seek_to_time(target)
    workspace.wait_for(
        lambda: timeline.playhead() >= target,
        description='Program playhead to reach the requested time',
        observe=timeline.playhead,
    )
    return timeline.playhead()


def _back_to_the_timeline(
    workspace: object,
    timeline: object,
    clip_id: str,
) -> None:
    """Return command focus to the Timeline the way the user does.

    Seeking with the real Preview playhead moves keyboard command focus to the
    Preview, and the Timeline owns Copy/Paste/Duplicate (a focus-local
    command), so the user clicks back into the Timeline before pasting. The
    already selected Clip is clicked again because that gesture keeps both the
    selection and the exact frame the test just seeked to, while a Time ruler
    click would round the playhead to the nearest ruler pixel.
    """

    timeline.select_clip(clip_id)
    workspace.wait_for(
        lambda: 'Focus the Timeline first.'
        not in timeline.edit_action_status_tip('paste'),
        description='the Timeline to own command focus again after seeking',
    )


def _copies(project, track_id: str = 'v1'):
    return [
        clip
        for clip in project.timeline.get_track(track_id).items
        if clip.id not in {'clip-1', 'clip-2'}
    ]


def test_copy_paste_loop_lands_on_the_target_and_survives_save_and_reopen(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    window_released = False
    try:
        path = _project_file(tmp_path / 'loop.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        assert timeline.edit_action('copy').isEnabled() is False
        assert 'Copy a Timeline clip first.' in (
            timeline.edit_action_status_tip('paste')
        )

        timeline.select_clip('clip-1')
        assert timeline.edit_action('copy').isEnabled()
        timeline.copy_clips_from_product_menu()
        assert session.observe().editing.history.entry_count == 0
        assert timeline.edit_action('paste').isEnabled()

        at = _seek(workspace, timeline, Time.seconds(6))
        _back_to_the_timeline(workspace, timeline, 'clip-1')
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: len(_copies(session.observe().project)) == 1,
            description='the pasted copy to be committed',
        )
        copy = _copies(session.observe().project)[0]
        assert copy.timeline_range == TimeRange(at, Time.seconds(4))
        assert session.observe().editing.history.entry_count == 1
        assert timeline.selected_clip_ids() == (copy.id,)
        workspace.wait_for(
            lambda: timeline.rendered_card_count() >= 3,
            description='the pasted card to be rendered',
        )

        timeline.click_undo()
        workspace.wait_for(
            lambda: _copies(session.observe().project) == [],
            description='Undo to remove the pasted copy',
        )
        assert session.observe().project.timeline.get_clip('clip-1') is not None
        timeline.click_redo()
        workspace.wait_for(
            lambda: len(_copies(session.observe().project)) == 1,
            description='Redo to restore the pasted copy',
        )
        assert _copies(session.observe().project)[0].id == copy.id

        workspace.save_current_project()
        workspace.wait_for(
            lambda: not window.workspace.observe().tabs[0].is_dirty,
            description='the project to become clean after Save',
        )
        window.hide()
        window.deleteLater()
        qt_application.processEvents()
        window_released = True

        reopened = WorkspaceWindow()
        try:
            workspace = _open(reopened, qt_application, path)[0]
            restored = _copies(_session(reopened).observe().project)[0]
            assert restored.id == copy.id
            assert restored.timeline_range == copy.timeline_range
            assert [item.id for item in restored.elements] == [
                item.id for item in copy.elements
            ]
            assert restored.compositing == copy.compositing
        finally:
            _dispose(reopened, qt_application)
    finally:
        if not window_released:
            _dispose(window, qt_application)


def test_paste_lands_on_the_changed_target_track(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'retarget.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        source = workspace.source_monitor()
        timeline.select_clip('clip-1')
        timeline.copy_clips_from_product_menu()
        # The user moves the target Track and the playhead before pasting.
        source.toggle_track_target('v1')
        source.toggle_track_target('v2')
        workspace.wait_for(
            lambda: source.track_target_ids() == ('v2',),
            description='the target Track to move to V2',
        )
        timeline.focus_timeline()
        workspace.wait_for(
            lambda: timeline.edit_action('paste').isEnabled(),
            description='Paste to stay available for the new target Track',
        )
        at = _seek(workspace, timeline, Time.seconds(10))
        _back_to_the_timeline(workspace, timeline, 'clip-1')
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: len(_copies(session.observe().project, 'v2')) == 1,
            description='the copy to land on the target Track',
        )
        project = session.observe().project
        landed = _copies(project, 'v2')[0]
        assert landed.timeline_range == TimeRange(at, Time.seconds(4))
        assert _copies(project, 'v1') == []
        assert session.observe().editing.history.entry_count == 1
    finally:
        _dispose(window, qt_application)


def test_shortcuts_paste_and_duplicate_are_one_transaction_each(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from PySide6.QtGui import QKeySequence
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'shortcut.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        assert timeline.edit_action('copy').shortcut() == QKeySequence(
            QKeySequence.StandardKey.Copy
        )
        assert timeline.edit_action('paste').shortcut() == QKeySequence(
            QKeySequence.StandardKey.Paste
        )
        assert timeline.edit_action('duplicate').shortcut() == QKeySequence(
            'Ctrl+D'
        )

        timeline.select_clip('clip-1')
        qt_application.processEvents()
        assert timeline.edit_action('copy').isEnabled()
        timeline.press_clipboard_shortcut('copy')
        assert session.observe().editing.history.entry_count == 0

        _seek(workspace, timeline, Time.seconds(6))
        timeline.select_clip('clip-1')
        qt_application.processEvents()
        assert timeline.edit_action('paste').isEnabled()
        timeline.press_clipboard_shortcut('paste')
        workspace.wait_for(
            lambda: len(_copies(session.observe().project)) == 1,
            description='the shortcut paste to commit one copy',
        )
        assert session.observe().editing.history.entry_count == 1

        timeline.select_clip('clip-2')
        qt_application.processEvents()
        assert timeline.edit_action('duplicate').isEnabled()
        timeline.press_clipboard_shortcut('duplicate')
        workspace.wait_for(
            lambda: session.observe().editing.history.entry_count == 2,
            description='the Duplicate shortcut to commit once',
        )
        duplicated = [
            clip
            for clip in _copies(session.observe().project)
            if clip.timeline_range.start == Time.seconds(16)
        ]
        assert len(duplicated) == 1
        assert duplicated[0].timeline_range == TimeRange(
            Time.seconds(16), Time.seconds(4)
        )
    finally:
        _dispose(window, qt_application)


def test_text_input_focus_keeps_native_copy_and_paste(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'text.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        timeline.select_clip('clip-1')
        assert timeline.edit_action('copy').isEnabled()

        workspace.open_captions()
        page = window._tabs.currentWidget()
        editor = page.findChild(QLineEdit, 'captionTrackName')
        assert editor is not None
        editor.setFocus()
        qt_application.processEvents()
        workspace.wait_for(
            lambda: not timeline.edit_action('copy').isEnabled(),
            description='Timeline copy to be disabled by text focus',
        )
        assert not timeline.edit_action('paste').isEnabled()

        previous = session.observe().editing.history
        QApplication.clipboard().setText('Track name from clipboard')
        QTest.keyClick(
            editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier
        )
        QTest.keyClick(
            editor, Qt.Key.Key_V, Qt.KeyboardModifier.ControlModifier
        )
        qt_application.processEvents()
        assert editor.text() == 'Track name from clipboard'
        assert session.observe().editing.history == previous
        QApplication.clipboard().clear()
    finally:
        _dispose(window, qt_application)


def test_missing_target_disables_paste_with_a_localized_reason(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'missing-target.movix')
        workspace, timeline, session = _open(window, qt_application, path)
        timeline.select_clip('clip-1')
        timeline.copy_clips_from_product_menu()
        workspace.wait_for(
            lambda: 'Set one target Media track first.' in (
                timeline.edit_action_status_tip('paste')
            ),
            description='the missing-target reason to be projected',
        )
        assert not timeline.edit_action('paste').isEnabled()
        before = session.observe()
        timeline.paste_clips_from_product_menu()
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert _copies(after.project) == []
    finally:
        _dispose(window, qt_application)


def test_locked_target_track_disables_paste_and_refuses_without_side_effects(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'locked.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        timeline.select_clip('clip-1')
        timeline.copy_clips_from_product_menu()
        assert timeline.edit_action('paste').isEnabled()

        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: timeline.track_lock_active(0),
            description='the target Track to become locked',
        )
        _seek(workspace, timeline, Time.seconds(6))
        timeline.select_clip('clip-2')
        qt_application.processEvents()
        before = session.observe()
        timeline.paste_clips_from_product_menu()
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert _copies(after.project) == []
    finally:
        _dispose(window, qt_application)


def test_paste_collision_on_the_target_track_is_refused(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _project_file(tmp_path / 'collision.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v1'
        )
        timeline.select_clip('clip-1')
        timeline.copy_clips_from_product_menu()
        # The playhead sits on existing content: the paste must refuse.
        _seek(workspace, timeline, Time.seconds(12))
        timeline.select_clip('clip-2')
        qt_application.processEvents()
        before = session.observe()
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: 'overlap' in window.statusBar().currentMessage().lower(),
            description='the typed overlap refusal to be reported',
        )
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert _copies(after.project) == []
    finally:
        _dispose(window, qt_application)


def test_second_tab_has_no_copy_cache_and_refuses_paste(
    qt_application: object,
    tmp_path: Path,
) -> None:
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        first_path = _project_file(tmp_path / 'first.movix')
        second_path = _project_file(tmp_path / 'second.movix')
        workspace, timeline, session = _open(
            window, qt_application, first_path, 'v1'
        )
        timeline.select_clip('clip-1')
        timeline.copy_clips_from_product_menu()
        assert timeline.edit_action('paste').isEnabled()

        assert window.open_project(second_path) is not None
        workspace.wait_for(
            lambda: window._tabs.count() == 2,
            description='a second project tab to open',
        )
        second_timeline = workspace.timeline()
        workspace.wait_for(
            lambda: second_timeline.rendered_card_count() >= 2,
            description='the second tab cards to render',
        )
        second_session = _session(window)
        second_timeline.select_clip('clip-1')
        workspace.wait_for(
            lambda: not second_timeline.edit_action('paste').isEnabled(),
            description='the second tab Paste to stay disabled',
        )
        assert 'Copy a Timeline clip first.' in (
            second_timeline.edit_action_status_tip('paste')
        )
        before = second_session.observe()
        second_timeline.paste_clips_from_product_menu()
        after = second_session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert _copies(after.project) == []
    finally:
        _dispose(window, qt_application)


class _HeldTransitionHandles:
    """Hold transition handle proofs at the production owner port.

    The app admission owner asks ``TransitionHandleOwner.submit`` for the fresh
    handle evidence of every copied cut. Holding that one continuation makes
    the verification window deterministic instead of one event turn wide, so a
    test can observe the in-flight state and then release the proof in a
    controlled order. The holder is a port double only: the real owner, the
    real decode and the real delivery shapes are unchanged.
    """

    def __init__(self, owner: object) -> None:
        self._owner = owner
        self._original = owner.submit
        self._held: list[Any] = []
        owner.submit = self._submit

    def _submit(self, request: object, continuation: object) -> object:
        def buffer(delivery: object) -> None:
            self._held.append(lambda: continuation(delivery))

        return self._original(request, buffer)

    @property
    def pending(self) -> int:
        return len(self._held)

    def release(self) -> None:
        """Deliver every held proof, in the order the owner produced it."""

        while self._held:
            self._held.pop(0)()

    def restore(self) -> None:
        self._owner.submit = self._original


def _hold_transition_handles(window: object) -> _HeldTransitionHandles:
    """Install the handle-proof holder for the window's real owner."""

    return _HeldTransitionHandles(window.workspace.transition_handle_owner)


def _select_both_cut_clips(workspace: object, timeline: object) -> None:
    """Select the two Clips one copied Cross Dissolve binds.

    The first Clip is selected last so it stays the primary selection and the
    copy anchor: the group then maps its own start onto the paste time.
    """

    timeline.select_clip('clip-2')
    timeline.toggle_clip_selection('clip-1')
    workspace.wait_for(
        lambda: set(timeline.selected_clip_ids()) == {'clip-1', 'clip-2'}
        and timeline.selected_clip_ids()[0] == 'clip-1',
        description='both Clips of the cut to be selected with clip-1 primary',
    )


def test_copied_transition_paste_is_verified_then_committed_once(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """Verification is observable, then the paste commits exactly once.

    The handle proof is held at the production owner port, so the in-flight
    state is a deterministic window rather than one event turn: the window can
    prove the Project is untouched while verifying, that the only commit is the
    verified one, and that nothing stays pending or "Verifying" afterwards.
    """

    pytest.importorskip('av')
    from movix.core import TransitionAlignment, TransitionKind
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    held = None
    try:
        path = _transition_project_file(tmp_path / 'transition.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        before = session.observe()
        original = before.project.timeline.transitions
        assert len(original) == 1
        timeline.copy_clips_from_product_menu()

        held = _hold_transition_handles(window)
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: held.pending == 1,
            description='the copied transition handle proof to be in flight',
            observe=lambda: held.pending,
        )
        assert 'Verifying copied transition' in window.statusBar().currentMessage()
        assert len(window._pending_paste_admissions) == 1
        # Verification never touches the Project, history or revision.
        pending = session.observe()
        assert pending.editing.version == before.editing.version
        assert pending.editing.history == before.editing.history
        assert pending.project.timeline.transitions == original
        assert _copies(pending.project, 'v2') == []

        held.release()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 2,
            description=
                'the verified paste to commit copies and transition together',
            timeout_ms=30_000,
        )
        workspace.wait_for(
            lambda: not window._pending_paste_admissions,
            description='the finished verification to release its admission',
        )
        assert 'Verifying' not in window.statusBar().currentMessage()
        assert 'Pasted 2 clips' in window.statusBar().currentMessage()
        after = session.observe()
        assert after.editing.history.entry_count == 1
        assert after.state.project_revision == before.state.project_revision + 1
        copies = _copies(after.project, 'v2')
        assert len(copies) == 2
        assert _copies(after.project, 'v1') == []
        assert sorted(clip.timeline_range.start for clip in copies) == [
            Time.zero(),
            Time.seconds(4),
        ]
        pasted = [
            item
            for item in after.project.timeline.transitions
            if item.id != original[0].id
        ]
        assert len(pasted) == 1
        assert pasted[0].kind is TransitionKind.CROSS_DISSOLVE
        assert pasted[0].alignment is TransitionAlignment.CENTER
        assert pasted[0].duration_frames == original[0].duration_frames
        assert pasted[0].track_id == 'v2'
        assert {pasted[0].left_clip_id, pasted[0].right_clip_id} == {
            clip.id for clip in copies
        }
        selected = timeline.selected_clip_ids()
        assert set(selected) == {clip.id for clip in copies}
        assert selected[0] == pasted[0].left_clip_id
        # The verified paste is one commit: no second insertion, no second
        # history entry, and no leftover admission.
        assert window._pending_paste_admissions == {}
        assert len(_copies(after.project, 'v2')) == 2

        timeline.click_undo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 1,
            description='one Undo to remove the copies and their transition',
        )
        undone = session.observe().project.timeline
        assert undone.transitions == original
        assert _copies(session.observe().project, 'v2') == []
        timeline.click_redo()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 2,
            description='one Redo to restore the copies and their transition',
        )
        assert session.observe().editing.history.entry_count == 1
    finally:
        if held is not None:
            held.restore()
        _dispose(window, qt_application)


def test_verified_transition_paste_is_discarded_after_a_project_change(
    qt_application: object,
    tmp_path: Path,
) -> None:
    """A verified result that outlives its revision is dropped, not applied.

    The handle proof is held while a real Timeline edit commits a new Project
    revision. The admission identity is then stale, so the delivery must be
    discarded with the typed reason, one history entry (the unrelated edit) and
    no partial insert of the copies or their transition.
    """

    pytest.importorskip('av')
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    held = None
    try:
        path = _transition_project_file(tmp_path / 'stale.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        before = session.observe()
        original = before.project.timeline.transitions
        timeline.copy_clips_from_product_menu()

        held = _hold_transition_handles(window)
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: held.pending == 1,
            description='the copied transition handle proof to be in flight',
            observe=lambda: held.pending,
        )

        # A real user edit commits a new revision while verification runs. It
        # locks the source Track, so the target Track and the copy plan itself
        # stay valid: only the admission's Project revision moves.
        timeline.toggle_track_lock(0)
        workspace.wait_for(
            lambda: session.observe().state.project_revision
            == before.state.project_revision + 1,
            description='the unrelated edit to commit one new revision',
        )
        edited = session.observe()
        assert edited.editing.history.entry_count == 1
        assert len(edited.project.timeline.transitions) == 1

        held.release()
        workspace.wait_for(
            lambda: 'project changed'
            in window.statusBar().currentMessage().lower(),
            description='the stale verified paste to be refused explicitly',
            timeout_ms=30_000,
        )
        workspace.wait_for(
            lambda: not window._pending_paste_admissions,
            description='the stale admission to be released',
        )
        after = session.observe()
        assert after.project.timeline.transitions == original
        assert _copies(after.project, 'v2') == []
        assert after.editing.history.entry_count == 1
        assert after.state.project_revision == before.state.project_revision + 1
        assert after.project.timeline.get_track('v2').items == ()
    finally:
        if held is not None:
            held.restore()
        _dispose(window, qt_application)


def test_synchronous_verification_outcome_is_never_dropped(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    """A terminal delivery produced inside the start call is still consumed.

    The app owner may report a terminal outcome synchronously from inside
    ``begin_clip_paste_admission`` (a failed native cancel token does). The
    window must consume that delivery after registering its runner instead of
    discarding it, so a failed verification always ends with its typed reason
    and never leaves the user on a permanent ``Verifying``.
    """

    pytest.importorskip('av')
    from movix.app import (
        ClipPasteAdmissionDelivery,
        ClipPasteAdmissionFailure,
        ClipPasteAdmissionLifecycle,
    )
    from movix.ui.qt import WorkspaceWindow
    from movix.ui.qt import product_shell

    real_begin = product_shell.begin_clip_paste_admission
    injected: list[str] = []

    def begin(**kwargs: object) -> object:
        continuation = kwargs['continuation']
        captured: list[object] = []
        args = dict(kwargs)
        args['continuation'] = captured.append
        runner = real_begin(**args)
        if not captured:
            captured.append(
                ClipPasteAdmissionDelivery(
                    runner.subscription_id,
                    runner.request,
                    ClipPasteAdmissionLifecycle.FAILED,
                    failure=ClipPasteAdmissionFailure.WORKER_UNAVAILABLE,
                    failure_detail='handle',
                )
            )
        injected.append('sync')
        for delivery in captured:
            continuation(delivery)
        return runner

    monkeypatch.setattr(product_shell, 'begin_clip_paste_admission', begin)
    window = WorkspaceWindow()
    try:
        path = _transition_project_file(tmp_path / 'sync-delivery.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        before = session.observe()
        timeline.copy_clips_from_product_menu()
        timeline.paste_clips_from_product_menu()
        assert injected, 'the admission was never started'
        workspace.wait_for(
            lambda: 'transition verification is unavailable'
            in window.statusBar().currentMessage().lower(),
            description='the synchronous failure to be reported',
            timeout_ms=30_000,
        )
        assert window._pending_paste_admissions == {}
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert after.project.timeline.transitions == (
            before.project.timeline.transitions
        )
        assert _copies(after.project, 'v2') == []
    finally:
        _dispose(window, qt_application)


def test_transition_paste_verification_failure_leaves_no_side_effects(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    pytest.importorskip('av')
    from movix.app import _transition_admission as admission_module
    from movix.media import MediaError
    from movix.ui.qt import WorkspaceWindow

    class _FailingDecode:
        def decode_at(self, source_time, *, generation, cancelled=None):
            raise MediaError('media_decode_failed', 'decode failed')

        def close(self) -> None:
            return

    monkeypatch.setattr(
        admission_module,
        'open_preview_video_session',
        lambda source, *, cancel_token=None: _FailingDecode(),
    )
    window = WorkspaceWindow()
    try:
        path = _transition_project_file(tmp_path / 'failed.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        timeline.copy_clips_from_product_menu()
        before = session.observe()
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: 'transition handle'
            in window.statusBar().currentMessage().lower(),
            description='the typed verification failure to be reported',
            timeout_ms=30_000,
        )
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert after.state == before.state
        assert after.project.timeline.transitions == (
            before.project.timeline.transitions
        )
        assert _copies(after.project, 'v2') == []
    finally:
        _dispose(window, qt_application)


def test_verified_paste_reports_a_synchronous_failure_and_retries_once(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    """A handle owner that fails inside submit still ends the pending paste.

    The failure is reported, the pending admission is released, the Project is
    untouched, and the same intent succeeds once the native cancel token is
    available again.
    """

    pytest.importorskip('av')
    from movix.app import (
        _transition_admission as admission_module,
    )
    from movix.ui.qt import WorkspaceWindow

    original_token = admission_module.PreviewVideoCancelToken
    failing = True
    attempts: list[int] = []

    def token():
        attempts.append(1)
        if failing:
            raise RuntimeError('native cancel token unavailable')
        return original_token()

    monkeypatch.setattr(
        admission_module, 'PreviewVideoCancelToken', token
    )
    window = WorkspaceWindow()
    try:
        path = _transition_project_file(tmp_path / 'sync-failure.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        before = session.observe()
        timeline.copy_clips_from_product_menu()

        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: 'transition handles could not be verified'
            in window.statusBar().currentMessage().lower(),
            description='the synchronous handle failure to be reported',
            timeout_ms=30_000,
        )
        assert attempts, 'the handle owner was never asked'
        assert window._pending_paste_admissions == {}
        failed = session.observe()
        assert failed.editing.version == before.editing.version
        assert failed.editing.history == before.editing.history
        assert failed.project.timeline.transitions == (
            before.project.timeline.transitions
        )
        assert _copies(failed.project, 'v2') == []

        failing = False
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: len(session.observe().project.timeline.transitions) == 2,
            description='the retried verified paste to commit',
            timeout_ms=30_000,
        )
        after = session.observe()
        assert after.editing.history.entry_count == 1
        assert len(_copies(after.project, 'v2')) == 2
        assert window._pending_paste_admissions == {}
    finally:
        _dispose(window, qt_application)



def test_verified_paste_reports_a_failure_that_happens_before_any_work(
    qt_application: object,
    tmp_path: Path,
    monkeypatch: object,
) -> None:
    """A GUI-thread admission failure is still reported and released.

    When the observation owner refuses the batch up front (for example while
    the Workspace is shutting down) the admission fails synchronously on the
    GUI thread, before any subscription exists. The window must report it and
    drop the pending admission instead of discarding the delivery as unknown.
    """

    pytest.importorskip('av')
    from movix.ui.qt import WorkspaceWindow

    window = WorkspaceWindow()
    try:
        path = _transition_project_file(tmp_path / 'no-batch.movix')
        workspace, timeline, session = _open(
            window, qt_application, path, 'v2'
        )
        _select_both_cut_clips(workspace, timeline)
        before = session.observe()
        timeline.copy_clips_from_product_menu()
        owner = window.workspace.media_observation_owner

        def refuse(request, continuation):
            raise RuntimeError('the observation owner is closed')

        monkeypatch.setattr(owner, 'subscribe_batch', refuse)
        timeline.paste_clips_from_product_menu()
        workspace.wait_for(
            lambda: 'transition verification is unavailable'
            in window.statusBar().currentMessage().lower(),
            description='the up-front admission failure to be reported',
            timeout_ms=30_000,
        )
        assert window._pending_paste_admissions == {}
        after = session.observe()
        assert after.editing.version == before.editing.version
        assert after.editing.history == before.editing.history
        assert _copies(after.project, 'v2') == []
    finally:
        _dispose(window, qt_application)
